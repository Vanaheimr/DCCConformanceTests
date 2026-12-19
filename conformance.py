"""Run from the repository root after building both adapters."""
import argparse
import json
import shutil
import subprocess
import sys
from collections import Counter
from copy import deepcopy
from itertools import chain
from pathlib import Path

from lxml import etree as ET

import domain_checks
import signatures
from vectors import DCC, SI, READINGS, baseline, shared, mutations, lexical

sys.path.insert(0, str(Path("libs/dcclib/src").resolve()))
from dcclib.validation import XsdValidator

VERSION = "3.4.0-rc.4"
HINT = "{http://www.w3.org/2001/XMLSchema-instance}schemaLocation"
NET = Path("libs/DCC.NET/DCC/Schemas/v3.4.0")
TS = Path("libs/DCC.TS/schemas/v3.4.0")
PTB = Path("libs/xsd-dcc/dcc.xsd")
RUNNERS = {
    signatures.NET: ["dotnet", "runners/net/bin/Release/net11.0/Runner.dll"],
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


def content(node):
    # Compare expanded names, ordered children and exact leaf text, including decimal scale.
    attrs = sorted((k, v) for k, v in node.items() if k != HINT)
    children = [(content(child), (child.tail or "").strip()) for child in node
                if isinstance(child.tag, str)]
    if node.tag == DCC + "administrativeData":  # xs:all, unlike the ordered result sequence
        children.sort(key=lambda pair: pair[0][0])
    return node.tag, attrs, (node.text or "").strip() if children else node.text, children


def run(runner, docs, *options):
    if not docs:
        return {}
    if runner == signatures.PORTABLE:
        command = [*RUNNERS[signatures.NET], "--portable"]
    elif runner == signatures.ADAPTER:
        command = [*RUNNERS[signatures.NET], "--adapter"]
    elif runner == signatures.ED_ADAPTER:
        command = [*RUNNERS[signatures.NET], "--ed-adapter"]
    elif runner == signatures.LIBRARY and any(flag in options for flag in ("--sign", "--verify", "--kat")):
        command = ["node", "runners/dcc-signatures-cli.mjs"]
    elif runner == signatures.TS:
        command = ["node", "runners/signatures.mts"]
    else:
        command = RUNNERS[runner]
    result = subprocess.run([*command, *options], input=json.dumps(docs), stdout=subprocess.PIPE,
                            encoding="utf8", check=True, timeout=300)
    output = json.loads(result.stdout)
    if output.keys() != docs.keys():
        raise ValueError(f"Incomplete response from {runner}")
    return output


MODELS = ("DCC.NET", "DCC.TS")


def projection(doc):
    groups = doc.find(DCC + "measurementResults").findall(DCC + "measurementResult")
    results = [group.find(DCC + "results").findall(DCC + "result") for group in groups]
    readings = []
    for group in results:
        for result in group:
            for quantity in result.find(DCC + "data").findall(DCC + "quantity"):
                for real in quantity.findall(SI + "real"):
                    readings.append([real.findtext(SI + "value"), real.findtext(SI + "unit")])
    return {"id": doc.findtext(".//" + DCC + "uniqueIdentifier"),
            "counts": [len(group) for group in results], "readings": readings}


def binary(docs, check):
    golden = json.loads(Path("vectors/mcbor.json").read_text("utf8"))
    if golden.keys() != READINGS.keys():
        raise ValueError("Scalar and CBOR vector IDs must match")
    inputs = {k: xml for k, xml in docs.items() if k in READINGS}
    for writer, reader in (MODELS, MODELS[::-1]):
        encoded = {}
        for key, result in run(writer, inputs, "--encode").items():
            check(f"{writer}/{key}/mcbor", result.get("hex") == golden[key], result)
            if result.get("hex"):
                encoded[key] = result["hex"]
        for key, result in run(reader, encoded, "--decode").items():
            check(f"{writer}->{reader}/{key}/mcbor", result.get("reading") == READINGS[key], result)


def known_city_loss(key, path, original, actual):
    # Match only the exact loss of the added second city. No other change is allowed.
    if key not in ("mut-duplicate-32-city", "mut-duplicate-42-city") or "DCC.NET" not in path:
        return False
    expected = deepcopy(original)
    city = expected.find(f".//{DCC}city[.='Berlin']")
    if city is None:
        return False
    city.getparent().remove(city)
    return content(expected) == content(actual)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--extended", action="store_true", help="Run the full structural mutation matrix")
    parser.add_argument("--case", help="Replay one ID, including extended cases")
    parser.add_argument("--profile", help="Replay one signature or composite profile")
    parser.add_argument("--suite", choices=["all", "xml", "signatures", "composite", "schematron", "metrology"],
                        default="all")
    parser.add_argument("--require-pq", action="store_true", help="Require .NET ML-DSA and the four core CompositeMLDsa profiles")
    parser.add_argument("--strict", action="store_true", help="Fail on known deviations too")
    parser.add_argument("--export", action="store_true", help="Write selected XML inputs to results/inputs")
    args = parser.parse_args()
    if args.case and args.profile:
        parser.error("--case and --profile cannot be combined")
    if args.case and args.suite not in ("all", "xml"):
        parser.error("--case selects an XML vector")
    if args.profile and args.suite not in ("all", "signatures", "composite"):
        parser.error("--profile selects a signature or composite profile")
    if args.case:
        args.suite = "xml"
    if args.profile:
        if args.suite == "all":
            args.suite = "signatures"
        if args.profile not in signatures.all_profiles(args.suite == "composite"):
            parser.error(f"Unknown profile {args.profile!r}")
    xsd = validator()
    checks = []
    results = Path("results")
    results.mkdir(exist_ok=True)
    if args.export and args.suite in ("all", "xml"):
        shutil.rmtree(results / "inputs", ignore_errors=True)

    def check(name, passed, detail="", known=None):
        status = "pass" if passed else "known" if known else "fail"
        checks.append({"name": name, "status": status, "passed": passed,
                       "detail": "" if passed else str(detail), "finding": known if not passed else None})
        if not passed:
            print(status.upper(), name, known or str(detail)[:300])

    extended = args.extended or bool(args.case)
    cases = {}
    docs = {}
    sources = chain(baseline(extended), shared(), mutations(extended), lexical())
    if args.suite == "metrology":
        sources = (row for row in shared() if row[0] in READINGS)
    elif args.suite in ("signatures", "composite", "schematron"):
        sources = ()
    for key, doc, expected in sources:
        if args.case and args.case != key:
            continue
        if key in cases:
            raise ValueError(f"Duplicate vector ID {key}")
        verdict = xsd.validate_tree(doc)
        if expected is None:
            expected = verdict.is_valid
        else:
            known = "XML-01" if (key == "mut-base64-2" and not expected and
                                 doc.findtext(".//" + DCC + "dataBase64") == "%%%!") else None
            check(f"dcclib/{key}", verdict.is_valid == expected,
                  verdict.errors or f"expected {expected}, got {verdict.is_valid}", known)
        cases[key] = (doc, expected)
        docs[key] = ET.tostring(doc, encoding="unicode")
        if args.export:
            (results / "inputs").mkdir(exist_ok=True)
            (results / "inputs" / f"{key}.xml").write_text(docs[key], encoding="utf8")
    if args.case and not cases:
        parser.error(f"Unknown vector {args.case!r}")

    positives = {k: xml for k, xml in docs.items() if cases[k][1] and not k.startswith("lexical-")}
    validation_only = {k: xml for k, xml in docs.items() if k not in positives}

    def verify(path, key, result):
        original = cases[key][0]
        if path.split("->")[-1] in MODELS:
            check(f"{path}/{key}/model", result.get("model") == projection(original),
                  result.get("error", result.get("model")))
        if not result.get("xml"):
            check(f"{path}/{key}/serialize", False, result)
            return
        try:
            doc = ET.fromstring(result["xml"].encode())
        except ET.XMLSyntaxError as exc:
            known = "JS-01" if (path == "dcc-js" and key in ("prefix-aliases", "prefix-default")
                                and exc.code == 201 and "Namespace prefix dcc on digitalCalibrationCertificate"
                                in str(exc)) else None
            check(f"{path}/{key}/syntax", False, exc, known)
            return
        verdict = xsd.validate_tree(doc)
        check(f"{path}/{key}/xsd", verdict.is_valid, verdict.errors)
        known = "NET-02" if known_city_loss(key, path, original, doc) else None
        check(f"{path}/{key}/content", doc.get("schemaVersion") == VERSION and content(doc) == content(original),
              result["xml"], known)
        return verdict.is_valid

    for writer in RUNNERS if args.suite in ("all", "xml") else ():
        outputs = run(writer, positives)
        if writer in MODELS:
            outputs.update(run(writer, validation_only, "--validate"))
            for key, result in outputs.items():
                expected = cases[key][1]
                check(f"{writer}/{key}/validate", result.get("valid") == expected, result)
                if writer == "DCC.NET":
                    known = "NET-01" if (key == "mut-duplicate-20-item" and not expected
                                         and result.get("streamValid") is True
                                         and result.get("valid") is False) else None
                    check(f"{writer}/{key}/stream", result.get("streamValid") == expected, result, known)
        serialized = {}
        for key in positives:
            if verify(writer, key, outputs[key]):
                serialized[key] = outputs[key]["xml"]
        for reader in RUNNERS:
            if writer != reader:
                for key, result in run(reader, serialized).items():
                    verify(f"{writer}->{reader}", key, result)
    if args.suite in ("all", "xml"):
        binary(positives, check)
    skipped = []
    signature_paths = {}
    peers = {}
    providers = {}
    if args.suite in ("all", "signatures", "composite"):
        atomic_only = args.suite == "composite"
        skipped, providers, peers = signatures.exercise(run, check, xsd, content, args.export,
                                                        args.require_pq, extended, atomic_only, args.profile)
        signature_paths = signatures.coverage(checks, peers)
        if providers:
            print("Composite .NET providers:", dict(Counter(chain.from_iterable(providers.values()))))
            print("Composite paths:", sum(signature_paths[p]["passed"] for p in providers), "/",
                  sum(signature_paths[p]["expected"] for p in providers))
        for profile, paths in signature_paths.items():
            if paths["passed"] != paths["expected"]:
                check(f"signatures/coverage/{profile}", False, paths)
    if args.suite in ("all", "schematron"):
        domain_checks.schematron(check, xsd)
    if args.suite in ("all", "metrology"):
        domain_checks.metrology(run, check, positives)
        domain_checks.calibration(run, check)

    failed = sum(c["status"] == "fail" for c in checks)
    known = sum(c["status"] == "known" for c in checks)
    mutations_valid = {k: expected for k, (_, expected) in cases.items() if k.startswith("mut-")}
    summary = (f"DCC {VERSION} | {args.suite} | {len(cases)} XML vectors | {len(mutations_valid)} mutations "
               f"({sum(mutations_valid.values())} valid) | {len(checks)} checks | "
               f"{known} known deviations | {len(skipped)} skipped groups | {failed} unexpected failures")
    print(summary)
    revisions = {p.name: subprocess.check_output(["git", "-C", str(p), "rev-parse", "HEAD"],
                                                text=True).strip()
                 for p in Path("libs").iterdir() if (p / ".git").exists()}
    findings = Counter(c["finding"] for c in checks if c["finding"])
    report = dict(summary=summary, revisions=revisions, strict=args.strict, findings=findings, skipped=skipped,
                  signaturePaths=signature_paths, signaturePeers=peers, compositeProviders=providers,
                  expectedValid={k: expected for k, (_, expected) in cases.items()}, checks=checks)
    (results / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    return int(bool(failed or (args.strict and known)))


if __name__ == "__main__":
    sys.exit(main())
