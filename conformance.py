"""Run from the repository root after building both adapters."""
import argparse
import json
import shutil
import subprocess
import sys
from collections import Counter
from itertools import chain
from pathlib import Path

from lxml import etree as ET

import domain_checks
import mcbor_suite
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
    elif runner == signatures.LIBRARY and any(
        flag in options for flag in ("--sign", "--verify", "--kat", "--export-key", "--import-key",
                                     "--mcbor-sign", "--mcbor-verify")
    ):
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


def _project_uncertainty_container(container):
    if container is None:
        return None
    child = next((c for c in container if isinstance(c.tag, str)), None)
    if child is None:
        return None
    if child.tag == SI + "standardMU":
        return {"kind": "standardMU", "value": child.findtext(SI + "valueStandardMU")}
    if child.tag == SI + "expandedMU":
        return {"kind": "expandedMU", "value": child.findtext(SI + "valueExpandedMU"),
                "k": child.findtext(SI + "coverageFactor"), "p": child.findtext(SI + "coverageProbability")}
    if child.tag == SI + "coverageIntervalMU":
        return {"kind": "coverageIntervalMU", "value": child.findtext(SI + "valueStandardMU"),
                "min": child.findtext(SI + "intervalMin"), "max": child.findtext(SI + "intervalMax"),
                "p": child.findtext(SI + "coverageProbability")}
    return None


def _project_uncertainty(real):
    return _project_uncertainty_container(real.find(SI + "measurementUncertaintyUnivariate"))


def _project_dsi(node, inherited_unit=None, inherited_sig=None, inherited_unc=None):
    if node.tag == SI + "real":
        sig = node.findtext(SI + "significantDigit")
        unc = _project_uncertainty(node)
        return {"kind": "real", "value": node.findtext(SI + "value"),
                "unit": node.findtext(SI + "unit") or inherited_unit,
                "label": node.findtext(SI + "label"),
                "significantDigit": int(sig) if sig is not None else inherited_sig,
                "uncertainty": unc if unc is not None else inherited_unc}
    if node.tag == SI + "realInterval":
        lo_inc = node.find(SI + "valueLowerBoundIncluded")
        hi_inc = node.find(SI + "valueUpperBoundIncluded")
        lower = lo_inc.text if lo_inc is not None else node.findtext(SI + "valueLowerBoundExcluded")
        upper = hi_inc.text if hi_inc is not None else node.findtext(SI + "valueUpperBoundExcluded")
        return {"kind": "realInterval", "lower": lower, "lowerInclusive": lo_inc is not None,
                "upper": upper, "upperInclusive": hi_inc is not None, "unit": node.findtext(SI + "unit")}
    if node.tag == SI + "complex":
        if node.find(SI + "valueReal") is not None:
            return {"kind": "complex", "form": "cartesian", "first": node.findtext(SI + "valueReal"),
                    "second": node.findtext(SI + "valueImag"), "unit": node.findtext(SI + "unit"),
                    "unitPhase": None}
        return {"kind": "complex", "form": "polar", "first": node.findtext(SI + "valueMagnitude"),
                "second": node.findtext(SI + "valuePhase"), "unit": node.findtext(SI + "unit"),
                "unitPhase": node.findtext(SI + "unitPhase")}
    if node.tag == SI + "constant":
        return {"kind": "constant", "value": node.findtext(SI + "value"), "unit": node.findtext(SI + "unit")}
    if node.tag == SI + "realList":
        list_unit = node.findtext(SI + "listUnit")
        list_sig_txt = node.findtext(SI + "listSignificantDigit")
        list_sig = int(list_sig_txt) if list_sig_txt is not None else None
        list_unc = _project_uncertainty_container(node.find(SI + "listMeasurementUncertaintyUnivariate"))
        return {"kind": "realList", "listUnit": list_unit,
                "items": [_project_dsi(child, list_unit, list_sig, list_unc) for child in node.findall(SI + "real")]}
    if node.tag == SI + "realListXMLList":
        return {"kind": "realListXMLList",
                "values": (node.findtext(SI + "valueXMLList") or "").split(),
                "units": (node.findtext(SI + "unitXMLList") or "").split()}
    if node.tag == SI + "list":
        return {"kind": "list", "children": [_project_dsi(c) for c in node
                                             if isinstance(c.tag, str) and c.tag not in (SI + "label", SI + "dateTime")]}
    if node.tag == SI + "hybrid":
        return {"kind": "hybrid", "representations": [_project_dsi(c) for c in node if isinstance(c.tag, str)]}
    if node.tag == DCC + "noQuantity":
        return {"kind": "noQuantity", "content": [c.text or "" for c in node.findall(DCC + "content")]}
    if node.tag == DCC + "charsXMLList":
        return {"kind": "charsXMLList", "values": (node.text or "").split()}
    return {"kind": ET.QName(node).localname}


def projection(doc):
    admin = doc.find(DCC + "administrativeData")
    core = admin.find(DCC + "coreData")
    software = [[s.findtext(DCC + "name/" + DCC + "content"), s.findtext(DCC + "release")]
                for s in admin.findall(DCC + "dccSoftware/" + DCC + "software")]
    items = [{"id": item.get("id"),
              "name": item.findtext(DCC + "name/" + DCC + "content"),
              "identifications": [[ident.findtext(DCC + "issuer"), ident.findtext(DCC + "value")]
                                  for ident in item.findall(DCC + "identifications/" + DCC + "identification")]}
             for item in admin.findall(DCC + "items/" + DCC + "item")]
    groups = doc.find(DCC + "measurementResults").findall(DCC + "measurementResult")
    results = [group.find(DCC + "results").findall(DCC + "result") for group in groups]
    readings = []
    quantities = []
    attachments = []
    for group in results:
        for result in group:
            data = result.find(DCC + "data")
            for quantity in data.findall(DCC + "quantity"):
                for real in quantity.findall(SI + "real"):
                    readings.append([real.findtext(SI + "value"), real.findtext(SI + "unit")])
                payload = next((c for c in quantity if isinstance(c.tag, str) and (
                    c.tag.startswith(SI) or c.tag in (DCC + "noQuantity", DCC + "charsXMLList"))), None)
                quantities.append({
                    "refId": (quantity.get("refId") or "").split(),
                    "value": _project_dsi(payload) if payload is not None else None,
                })
            for blob in data.findall(DCC + "byteData"):
                attachments.append({
                    "fileName": blob.findtext(DCC + "fileName"),
                    "mimeType": blob.findtext(DCC + "mimeType"),
                    "base64": "".join((blob.findtext(DCC + "dataBase64") or "").split()),
                })
    return {
        "id": core.findtext(DCC + "uniqueIdentifier"),
        "counts": [len(group) for group in results],
        "readings": readings,
        "admin": {
            "country": core.findtext(DCC + "countryCodeISO3166_1"),
            "usedLangs": [el.text for el in core.findall(DCC + "usedLangCodeISO639_1")],
            "mandatoryLangs": [el.text for el in core.findall(DCC + "mandatoryLangCodeISO639_1")],
            "beginDate": core.findtext(DCC + "beginPerformanceDate"),
            "endDate": core.findtext(DCC + "endPerformanceDate"),
            "location": core.findtext(DCC + "performanceLocation"),
            "software": software,
            "items": items,
            "respPersons": len(admin.findall(DCC + "respPersons/" + DCC + "respPerson")),
        },
        "quantities": quantities,
        "attachments": attachments,
    }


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


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--extended", action="store_true", help="Run the full structural mutation matrix")
    parser.add_argument("--case", help="Replay one ID, including extended cases")
    parser.add_argument("--profile", help="Replay one signature or composite profile")
    parser.add_argument("--suite", choices=["all", "xml", "mcbor", "signatures", "composite", "schematron", "metrology"],
                        default="all")
    parser.add_argument("--require-pq", action="store_true", help="Require .NET ML-DSA and the four core CompositeMLDsa profiles")
    parser.add_argument("--strict", action="store_true", help="Fail on known deviations too")
    parser.add_argument("--export", action="store_true", help="Write selected XML inputs to results/inputs")
    args = parser.parse_args()
    if args.case and args.profile:
        parser.error("--case and --profile cannot be combined")
    if args.case and args.suite not in ("all", "xml"):
        parser.error("--case selects an XML vector")
    if args.profile and args.suite not in ("all", "signatures", "composite", "mcbor"):
        parser.error("--profile selects a signature, composite or mcbor profile")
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
    elif args.suite in ("signatures", "composite", "schematron") or (args.suite == "mcbor" and args.profile):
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
        check(f"{path}/{key}/content", doc.get("schemaVersion") == VERSION and content(doc) == content(original),
              result["xml"])
        return verdict.is_valid

    for writer in RUNNERS if args.suite in ("all", "xml") else ():
        outputs = run(writer, positives)
        if writer in MODELS:
            outputs.update(run(writer, validation_only, "--validate"))
            for key, result in outputs.items():
                expected = cases[key][1]
                check(f"{writer}/{key}/validate", result.get("valid") == expected, result)
                if writer == "DCC.NET":
                    check(f"{writer}/{key}/stream", result.get("streamValid") == expected, result)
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
    private_paths = {}
    slh_providers = {}
    hash_slh_providers = {}
    hash_ml_providers = {}
    peers = {}
    providers = {}
    if args.suite in ("all", "signatures", "composite"):
        atomic_only = args.suite == "composite"
        skipped, providers, peers = signatures.exercise(run, check, xsd, content, args.export,
                                                        args.require_pq, extended, atomic_only, args.profile)
        signature_paths = signatures.coverage(checks, peers)
        private_paths = signatures.private_key_coverage(checks, peers)
        if private_paths:
            print("Private key exchange paths:", sum(row["passed"] for row in private_paths.values()), "/",
                  sum(row["expected"] for row in private_paths.values()))
            for profile, row in private_paths.items():
                if row["passed"] != row["expected"]:
                    check(f"private-keys/coverage/{profile}", False, row)
        for family, group in ((signatures.SLH, slh_providers), (signatures.HASH_SLH, hash_slh_providers),
                              (signatures.HASH_ML, hash_ml_providers)):
            for profile in family:
                if profile in peers:
                    group[profile] = [name for name in ("dotnet", "portable") if signatures.PROVIDERS[name] in peers[profile]]
        for label, group in (("SLH-DSA", slh_providers), ("HashSLH-DSA", hash_slh_providers),
                             ("HashML-DSA", hash_ml_providers), ("Composite", providers)):
            if group:
                print(label, ".NET providers:", dict(Counter(chain.from_iterable(group.values()))))
                print(label, "paths:", sum(signature_paths[p]["passed"] for p in group), "/",
                      sum(signature_paths[p]["expected"] for p in group))
        for profile, paths in signature_paths.items():
            if paths["passed"] != paths["expected"]:
                check(f"signatures/coverage/{profile}", False, paths)
    if args.suite in ("all", "schematron"):
        domain_checks.schematron(check, xsd)
    if args.suite in ("all", "metrology"):
        domain_checks.metrology(run, check, positives)
        domain_checks.calibration(run, check)
    mcbor_paths = {}
    if args.suite in ("all", "mcbor"):
        if args.profile is None:
            mcbor_suite.exercise_documents(run, check, xsd, content, projection, positives)
        dotnet_pq, mcbor_peers = mcbor_suite.exercise_signatures(run, check, args.export, extended, args.profile)
        if args.profile is None:
            mcbor_suite.exercise_xmldsig_bridge(run, check, dotnet_pq)
        mcbor_paths = mcbor_suite.coverage(checks, mcbor_peers)
        print("mCBOR COSE_Sign paths:", sum(r["passed"] for r in mcbor_paths.values()), "/",
              sum(r["expected"] for r in mcbor_paths.values()))
        for profile, row in mcbor_paths.items():
            if row["passed"] != row["expected"]:
                check(f"mcbor-signatures/coverage/{profile}", False, row)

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
                  signaturePaths=signature_paths, mcborSignaturePaths=mcbor_paths, privateKeyPaths=private_paths,
                  signaturePeers=peers, compositeProviders=providers,
                  slhProviders=slh_providers, hashSlhProviders=hash_slh_providers, hashMlProviders=hash_ml_providers,
                  expectedValid={k: expected for k, (_, expected) in cases.items()}, checks=checks)
    (results / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    return int(bool(failed or (args.strict and known)))


if __name__ == "__main__":
    sys.exit(main())
