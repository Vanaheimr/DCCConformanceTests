"""Shared, deterministic DCC input documents. No implementation generates the oracle."""
import json
from copy import deepcopy
from pathlib import Path

from lxml import etree as ET

ROOT = Path(__file__).parent
DCC = "{https://ptb.de/dcc}"
SI = "{https://ptb.de/si}"
READINGS = json.loads((ROOT / "readings.json").read_text("utf8"))


def baseline(extended):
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
    for field, values in [("valueExpandedMU", ["-0.01", "0,1", "INF"]),
                          ("coverageFactor", ["0", "0.99", "-1", "2e0"]),
                          ("coverageProbability", ["-0.01", "1.01", "95", "0,95"])]:
        for i, value in enumerate(values):
            mutated = deepcopy(measurement)
            mutated.find(".//" + SI + field).text = value
            yield f"mut-{field}-{i}", mutated, False
    for probability in ("0", "1", "0.00001", "0.99999"):
        boundary = deepcopy(measurement)
        boundary.find(".//" + SI + "coverageProbability").text = probability
        yield f"lexical-probability-{probability}", boundary, True
    invalid = deepcopy(measurement)
    invalid.find(".//" + SI + "coverageProbability").text = "1.5"
    yield "invalid-probability", invalid, False


def shared():
    base = ET.parse(str(ROOT / "certificate.xml")).getroot()
    for name, (value, unit) in READINGS.items():
        doc = deepcopy(base)
        doc.find(".//" + SI + "value").text = value
        doc.find(".//" + SI + "unit").text = unit
        yield name, doc, True

    for name, fragment in json.loads((ROOT / "quantities.json").read_text("utf8")).items():
        doc = deepcopy(base)
        quantity = doc.find(".//" + DCC + "quantity")
        wrapper = ET.fromstring(f'<root xmlns:dcc="{DCC[1:-1]}" xmlns:si="{SI[1:-1]}">{fragment}</root>')
        quantity.replace(quantity[0], wrapper[0])
        yield name, doc, True

    doc = deepcopy(base)
    groups = doc.find(DCC + "measurementResults")
    results = groups[0].find(DCC + "results")
    groups.append(deepcopy(groups[0]))
    groups[1].find(".//" + SI + "value").text = "-0.030"
    groups[1].find(".//" + SI + "unit").text = r"\ampere"
    for voltage in ("0.00", "400.00", "799.99"):
        extra = deepcopy(results[0])
        extra.find(".//" + SI + "value").text = voltage
        results.append(extra)
    yield "multiple-results", doc, True

    for tag in ("item", "respPerson", "software", "identification"):
        doc = deepcopy(base)
        first = doc.find(".//" + DCC + tag)
        other = deepcopy(first)
        if "id" in other.attrib:
            other.set("id", "meter2")
        first.addnext(other)
        yield "second-" + tag, doc, True

    doc = deepcopy(base)
    doc.find(".//" + DCC + "quantity").set("refId", "meter")
    yield "item-reference", doc, True

    for tag, values in [("performanceLocation", ["customer", "laboratoryBranch", "customerBranch", "other"]),
                        ("issuer", ["calibrationLaboratory", "customer", "owner", "other", "unknown"])]:
        for value in values:
            doc = deepcopy(base)
            doc.find(".//" + DCC + tag).text = value
            yield f"{tag}-{value}", doc, True

    doc = deepcopy(base)
    data = doc.find(".//" + DCC + "data")
    data.clear()
    attachment = ET.SubElement(data, DCC + "byteData")
    for tag, value in [("fileName", "Messung.bin"), ("mimeType", "application/octet-stream"),
                       ("dataBase64", "AAEC/f7/")]:
        ET.SubElement(attachment, DCC + tag).text = value
    yield "attachment", doc, True
    for i, bad in enumerate(["A", "A===", "%%%!", "YQ==YQ=="]):
        broken = deepcopy(doc)
        broken.find(".//" + DCC + "dataBase64").text = bad
        yield f"mut-base64-{i}", broken, False

    # Prefix spelling is independent of the namespace URI in XML.
    xml = ET.tostring(base, encoding="unicode")
    aliases = xml.replace("xmlns:dcc=", "xmlns:cert=").replace("dcc:", "cert:")
    aliases = aliases.replace("xmlns:si=", "xmlns:unit=").replace("si:", "unit:")
    yield "prefix-aliases", ET.fromstring(aliases.encode()), True
    default = xml.replace("xmlns:dcc=", "xmlns=").replace("dcc:", "")
    yield "prefix-default", ET.fromstring(default.encode()), True


def mutations(extended):
    base = ET.parse(str(ROOT / "certificate.xml")).getroot()
    changes = {
        "countryCodeISO3166_1": ["D", "DEU", "00"],
        "mandatoryLangCodeISO639_1": ["DE", "eng", "en-US", "d1"],
        "performanceLocation": ["invalid", "LABORATORY"],
        "beginPerformanceDate": ["2023-02-29", "2024-04-31", "2024-13-01", "2024-00-01"],
        "issuer": ["unknown-issuer"],
        "value": ["INF", "1.2.3", "--1", "1,23", "1 2", ""],
    }
    for tag, values in changes.items():
        for i, value in enumerate(values):
            doc = deepcopy(base)
            doc.find(".//" + (SI if tag == "value" else DCC) + tag).text = value
            yield f"mut-{tag}-{i}", doc, False
    for i, version in enumerate(["", "3.4", "3.4.0-rc.40", "3x4x0-rcx4"]):
        doc = deepcopy(base)
        doc.set("schemaVersion", version)
        yield f"mut-version-{i}", doc, False

    # Apply one edit to each element. The reference XSD classifies edits
    # that can be legal (optional children and repeatable sequences).
    for i, node in enumerate(base.iter()):
        label = f"{i:02}-{ET.QName(node).localname}"
        for op in (["drop", "duplicate", "swap", "namespace", "attribute"] if extended
                   else ["namespace"]):
            doc = deepcopy(base)
            target = list(doc.iter())[i]
            if op == "attribute":
                target.set("unexpectedAttribute", "x")
            elif op == "namespace":
                target.tag = "{urn:example:other}" + ET.QName(target).localname
            elif target.getparent() is None:
                continue
            elif op == "drop":
                target.getparent().remove(target)
            elif op == "duplicate":
                extra = deepcopy(target)
                if target.tag == DCC + "city":
                    extra.text = "Berlin"
                target.addnext(extra)
            elif target.getnext() is not None and target.tag != target.getnext().tag:
                target.getnext().addnext(target)
            else:
                continue
            yield f"mut-{op}-{label}", doc, None if op in ("drop", "duplicate", "swap") else False


def lexical():
    """Valid XML Schema lexical forms without a decimal-model round-trip contract."""
    base = ET.parse(str(ROOT / "certificate.xml")).getroot()
    for name, value in [("nan", "NaN"), ("exponent", "1E-5"), ("plus", "+0.0"),
                        ("scale29", "0." + "0" * 28 + "1")]:
        doc = deepcopy(base)
        doc.find(".//" + SI + "value").text = value
        yield "lexical-" + name, doc, True
