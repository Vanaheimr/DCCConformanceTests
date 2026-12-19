"""Run from the repository root after building both adapters."""
import argparse
import json
import subprocess
import sys
from copy import deepcopy
from pathlib import Path

from lxml import etree as ET

sys.path.insert(0, str(Path("libs/dcclib/src").resolve()))
from dcclib.validation import XsdValidator

VERSION = "3.4.0-rc.4"
DCC = "{https://ptb.de/dcc}"
SI = "{https://ptb.de/si}"
HINT = "{http://www.w3.org/2001/XMLSchema-instance}schemaLocation"
NET = Path("libs/DCC.NET/DCC/Schemas/v3.4.0")
TS = Path("libs/DCC.TS/schemas/v3.4.0")
PTB = Path("libs/xsd-dcc/dcc.xsd")
RUNNERS = {
    "DCC.NET": ["dotnet", "runners/net/bin/Debug/net11.0/Runner.dll"],
    "DCC.TS": ["node", "runners/node.mjs"],
    "dcc-js": ["node", "runners/node.mjs", "dcc-js"],
}


def validator():
    for name in ("dcc.xsd", "SI_Format.xsd", "xmldsig-core-schema.xsd"):
        reference = PTB if name == "dcc.xsd" else NET / name
        for folder in (TS, NET):
            if (folder / name).read_text("utf8") != reference.read_text("utf8"):
                raise ValueError(f"{folder / name} differs from {reference}")
    schema = ET.parse(str(PTB))
    if schema.getroot().get("version") != VERSION:
        raise ValueError(f"Expected PTB DCC {VERSION}")
    imports = {
        "https://www.ptb.de/si/v2.3.0/SI_Format.xsd": NET / "SI_Format.xsd",
        "https://www.ptb.de/dcc/d-sig/xmldsig-core-schema.xsd": NET / "xmldsig-core-schema.xsd",
    }
    for item in schema.findall("{http://www.w3.org/2001/XMLSchema}import"):
        item.set("schemaLocation", imports[item.get("schemaLocation")].resolve().as_uri())
    return XsdValidator.from_tree(schema.getroot())


def vectors(extended):
    base = ET.parse("libs/DCC.TS/tests/assets/minimal_v3.4.0.xml").getroot()
    yield "minimal-ts", base, True
    yield "minimal-net", ET.parse("libs/DCC.NET/DCCTests/TestAssets/minimal_v3.4.0.xml").getroot(), True
    localized = deepcopy(base)
    localized.find(".//" + DCC + "uniqueIdentifier").text = "Prüfung & Δ <42>"
    yield "unicode", localized, True

    for tag in ("administrativeData", "uniqueIdentifier", "measurementResults", "data",
                "coreData", "customer", "respPersons", "items", "dccSoftware"):
        doc = deepcopy(base)
        node = doc.find(".//" + DCC + tag)
        node.getparent().remove(node)
        yield "missing-" + tag, doc, False
    doc = deepcopy(base)
    del doc.attrib["schemaVersion"]
    yield "missing-version", doc, False
    doc = deepcopy(base)
    doc.find(".//" + DCC + "beginPerformanceDate").text = "2026-02-30"
    yield "invalid-date", doc, False
    doc = deepcopy(base)
    doc.insert(0, doc.find(DCC + "measurementResults"))
    yield "wrong-order", doc, False
    doc = deepcopy(base)
    doc.append(deepcopy(doc.find(DCC + "measurementResults")))
    yield "duplicate-results", doc, False

    values = ["800.00", "-0.0120"]
    if extended:
        values += [f"{i}.{'0' * scale}" for i in (-100, 0, 1, 99999) for scale in range(1, 9)]
    doc = ET.Element(base.tag, base.attrib, nsmap={**base.nsmap, "si": SI[1:-1]})
    doc.extend(deepcopy(base)[:])
    data = doc.find(".//" + DCC + "data")
    data.clear()
    real = ET.SubElement(ET.SubElement(data, DCC + "quantity"), SI + "real")
    ET.SubElement(real, SI + "value").text = "800.00"
    ET.SubElement(real, SI + "unit").text = r"\volt"
    for value in values:
        measurement = deepcopy(doc)
        measurement.find(".//" + SI + "value").text = value
        yield "voltage-" + value, measurement, True

    measurement = deepcopy(doc)
    real = measurement.find(".//" + SI + "real")
    real.remove(real.find(SI + "unit"))
    yield "missing-unit", measurement, False
    measurement = deepcopy(doc)
    measurement.find(".//" + SI + "value").text = "12,5"
    yield "decimal-comma", measurement, False
    measurement = deepcopy(doc)
    real = measurement.find(".//" + SI + "real")
    mu = ET.SubElement(ET.SubElement(real, SI + "measurementUncertaintyUnivariate"), SI + "expandedMU")
    for key, text in [("valueExpandedMU", "0.0040"), ("coverageFactor", "2"),
                      ("coverageProbability", "0.95")]:
        ET.SubElement(mu, SI + key).text = text
    yield "expanded-uncertainty", measurement, True
    invalid = deepcopy(measurement)
    invalid.find(".//" + SI + "coverageProbability").text = "1.5"
    yield "invalid-probability", invalid, False


def content(node):
    # Compare expanded names, ordered children and exact leaf text, including decimal scale.
    attrs = sorted((k, v) for k, v in node.items() if k != HINT)
    children = [(content(child), (child.tail or "").strip()) for child in node
                if isinstance(child.tag, str)]
    return node.tag, attrs, (node.text or "").strip() if children else node.text, children


def run(runner, docs):
    result = subprocess.run(RUNNERS[runner], input=json.dumps(docs), stdout=subprocess.PIPE,
                            encoding="utf8", check=True, timeout=120)
    output = json.loads(result.stdout)
    if output.keys() != docs.keys():
        raise ValueError(f"Incomplete response from {runner}")
    return output


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--extended", action="store_true")
    args = parser.parse_args()
    xsd = validator()
    checks = []

    def check(name, passed, detail=""):
        checks.append({"name": name, "passed": passed, "detail": "" if passed else str(detail)})
        if not passed:
            print("FAIL", name, str(detail)[:400])

    cases = {key: (doc, expected) for key, doc, expected in vectors(args.extended)}
    docs = {key: ET.tostring(doc, encoding="unicode") for key, (doc, _) in cases.items()}
    positives = {k: xml for k, xml in docs.items() if cases[k][1]}
    for key, (doc, expected) in cases.items():
        verdict = xsd.validate_tree(doc)
        check(f"dcclib/{key}", verdict.is_valid == expected, verdict.errors)

    def verify(path, xml, original):
        doc = ET.fromstring(xml.encode())
        verdict = xsd.validate_tree(doc)
        check(path + "/xsd", verdict.is_valid, verdict.errors)
        check(path + "/content", doc.get("schemaVersion") == VERSION and content(doc) == content(original),
              xml)

    for writer in RUNNERS:
        outputs = run(writer, positives if writer == "dcc-js" else docs)
        if writer != "dcc-js":
            for key, result in outputs.items():
                check(f"{writer}/{key}", result["valid"] == cases[key][1], result["errors"])
        serialized = {}
        for key in positives:
            xml = outputs[key]["xml"]
            if xml is None:
                check(f"{writer}/{key}/serialize", False, "No XML returned")
                continue
            verify(f"{writer}/{key}", xml, cases[key][0])
            serialized[key] = xml
        for reader in RUNNERS:
            if writer == reader:
                continue
            for key, result in run(reader, serialized).items():
                path = f"{writer}->{reader}/{key}"
                if result["xml"] is None:
                    check(path, False, result["errors"])
                else:
                    verify(path, result["xml"], cases[key][0])

    failed = sum(not c["passed"] for c in checks)
    summary = f"DCC {VERSION} | {len(cases)} vectors | {len(checks)} checks | {failed} failed"
    print(summary)
    revisions = {p.name: subprocess.check_output(["git", "-C", str(p), "rev-parse", "HEAD"],
                                                text=True).strip()
                 for p in Path("libs").iterdir() if (p / ".git").exists()}
    Path("results").mkdir(exist_ok=True)
    Path("results/report.json").write_text(json.dumps(
        dict(summary=summary, revisions=revisions, checks=checks), indent=2), encoding="utf8")
    return int(bool(failed))


if __name__ == "__main__":
    sys.exit(main())
