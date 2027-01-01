"""Run from the repository root after building the adapters."""
import argparse
import base64
import binascii
import json
import shutil
import subprocess
import sys
from collections import Counter
from copy import deepcopy
from dataclasses import dataclass
from itertools import chain
from pathlib import Path

from lxml import etree as ET

from suite import generated_suite, golden, resource_suite, rust_suite
from suite.crypto import composite, mcbor_suite, signatures, verification_suite
from suite.metrology import conformity_checks, decision_checks, domain_checks, joint_checks, validation_checks
from suite.schema import constraint_suite, path_suite, schematron_suite, uncertainty_suite
from suite.schema.xsd_paths import Schema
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


def valid_base64(text):
    # xs:base64Binary allows only XML whitespace and requires zero unused bits.
    compact = text.translate(str.maketrans("", "", " \t\r\n"))
    try:
        decoded = base64.b64decode(compact, validate=True)
    except (ValueError, binascii.Error):
        return False
    return base64.b64encode(decoded).decode("ascii") == compact


@dataclass
class InvalidAttachment:
    errors: list[str]
    is_valid: bool = False


class DccValidator(XsdValidator):
    def validate_tree(self, tree):
        result = super().validate_tree(tree)
        if result.is_valid:
            for node in tree.iter(DCC + "dataBase64"):
                if not valid_base64("".join(node.itertext())):
                    return InvalidAttachment([f"{node.getroottree().getpath(node)} is not xs:base64Binary"])
        return result


def validator(raw_ptb=False):
    for name in ("dcc.xsd", "SI_Format.xsd", "xmldsig-core-schema.xsd"):
        reference = PTB if name == "dcc.xsd" else NET / name
        for folder in (TS, NET, Path("libs/DCC.RS/schemas")):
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
    return (XsdValidator if raw_ptb else DccValidator).from_tree(schema.getroot())


def dcc_js_input(doc):
    """Rebind expanded element names for dcc-js on an unsigned copy only."""
    namespaces = {"dcc": DCC[1:-1], "si": SI[1:-1]}
    if any(doc.nsmap.get(prefix, uri) != uri for prefix, uri in namespaces.items()):
        raise ValueError("Conflicting dcc-js namespace binding")
    if doc.find(".//" + signatures.DS + "Signature") is not None:
        raise ValueError("Cannot rebind namespaces on signed XML")
    root = ET.Element(doc.tag, attrib=doc.attrib, nsmap=namespaces | doc.nsmap)
    root.text = doc.text
    root.extend(deepcopy(doc))
    xml = ET.tostring(root, encoding="unicode")
    if content(ET.fromstring(xml.encode())) != content(doc):
        raise ValueError("Rebinding namespaces changed the certificate")
    return xml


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
    if runner == rust_suite.RUST:
        command = [str(rust_suite.executable())]
    elif runner == signatures.PORTABLE:
        command = [*RUNNERS[signatures.NET], "--portable"]
    elif runner == signatures.ADAPTER:
        command = [*RUNNERS[signatures.NET], "--adapter"]
    elif runner == mcbor_suite.COSE_TS:
        command = ["node", "runners/cose-ts-cli.mjs"]
    elif runner == signatures.LIBRARY and any(
        flag in options for flag in ("--sign", "--verify", "--kat", "--export-key", "--import-key", "--golden-sign", "--assessment", "--resources",
                                     "--mcbor-sign", "--mcbor-verify", "--mcbor-x509-sign", "--mcbor-x509-verify")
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
    parser.add_argument("--case", help="Replay an XML, constraint or Schematron ID, or a generated index (0-999)")
    parser.add_argument("--seed", type=int, default=generated_suite.DEFAULT_SEED, help="Generated certificate seed")
    parser.add_argument("--profile", help="Replay one signature or composite profile")
    parser.add_argument("--suite", choices=["all", "xml", "uncertainty", "generated", "verification", "resources", "paths", "constraints", "rust", "golden", "mcbor", "signatures", "private-keys", "composite", "schematron", "metrology"],
                        default="all")
    parser.add_argument("--require-pq", action="store_true", help="Require .NET ML-DSA and the four core CompositeMLDsa profiles")
    parser.add_argument("--strict", action="store_true", help="Fail on known deviations too")
    parser.add_argument("--raw-ptb", action="store_true", help="Disable the Base64 guard and dcc-js namespace retry")
    parser.add_argument("--export", action="store_true", help="Write selected inputs under results/")
    args = parser.parse_args()
    if args.case and args.profile:
        parser.error("--case and --profile cannot be combined")
    if args.case and args.suite not in ("all", "xml", "constraints", "schematron", "generated"):
        parser.error("--case selects an XML, constraint, generated or Schematron vector")
    if args.suite == "generated" and args.case is not None and (not args.case.isdecimal() or int(args.case) >= generated_suite.LIMIT):
        parser.error("Generated --case must be an index from 0 to 999")
    if args.profile and args.suite not in ("all", "signatures", "private-keys", "composite", "mcbor"):
        parser.error("--profile selects a signature, private key, composite or mcbor profile")
    if args.case and args.suite == "all":
        args.suite = "xml"
    if args.profile:
        if args.suite == "all":
            args.suite = "signatures"
        if args.profile not in signatures.all_profiles(args.suite == "composite"):
            parser.error(f"Unknown profile {args.profile!r}")
    xsd = validator(args.raw_ptb)
    checks = []
    upstream = []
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

    def record_upstream(name, finding, detail):
        upstream.append(dict(name=name, finding=finding, passed=False, detail=str(detail)))
        print("UPSTREAM", name, finding)

    extended = args.extended or bool(args.case)
    cases = {}
    docs = {}
    sources = chain(baseline(extended), shared(), mutations(extended), lexical())
    if args.suite == "metrology":
        sources = (row for row in shared() if row[0] in READINGS)
    elif args.suite in ("signatures", "private-keys", "composite", "schematron", "verification", "resources", "uncertainty", "generated", "constraints", "rust") or (args.suite == "mcbor" and args.profile):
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
            path = "dcclib"
            if isinstance(verdict, InvalidAttachment):
                # The lexical check must never cover up a new dcclib disagreement.
                if known:
                    record_upstream(f"dcclib/{key}", known, "Accepted invalid xs:base64Binary")
                elif not expected:
                    check(f"dcclib/{key}", False, "Accepted invalid xs:base64Binary")
                path = "dcclib+base64"
            check(f"{path}/{key}", verdict.is_valid == expected,
                  verdict.errors or f"expected {expected}, got {verdict.is_valid}", known if args.raw_ptb else None)
        cases[key] = (doc, expected)
        docs[key] = ET.tostring(doc, encoding="unicode")
        if args.export:
            (results / "inputs").mkdir(exist_ok=True)
            (results / "inputs" / f"{key}.xml").write_text(docs[key], encoding="utf8")
    if args.case and args.suite == "xml" and not cases:
        parser.error(f"Unknown vector {args.case!r}")

    positives = {k: xml for k, xml in docs.items() if cases[k][1] and not k.startswith("lexical-")}
    validation_only = {k: xml for k, xml in docs.items() if k not in positives}

    retries = {}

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
            if known and not args.raw_ptb:
                record_upstream(f"{path}/{key}/syntax", known, exc)
                retries[key] = dcc_js_input(original)
            else:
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
        if writer == "dcc-js":
            for key, result in run(writer, retries).items():
                if verify("dcc-js+namespaces", key, result):
                    serialized[key] = result["xml"]
        for reader in RUNNERS:
            if writer != reader:
                for key, result in run(reader, serialized).items():
                    source = "dcc-js+namespaces" if writer == "dcc-js" and key in retries else writer
                    verify(f"{source}->{reader}", key, result)
    if args.suite in ("all", "xml"):
        binary(positives, check)
    skipped = []
    signature_paths = {}
    private_paths = {}
    private_xml = {}
    private_cose = {}
    slh_providers = {}
    hash_slh_providers = {}
    hash_ml_providers = {}
    peers = {}
    providers = {}
    if args.suite in ("all", "signatures", "private-keys", "composite"):
        private_only = args.suite == "private-keys"
        atomic_only = args.suite == "composite"
        skipped, providers, peers = signatures.exercise(run, check, xsd, content, args.export,
                                                        args.require_pq, extended, atomic_only, args.profile, private_only)
        if not private_only:
            signature_paths = signatures.coverage(checks, peers)
        private_paths = signatures.private_key_coverage(checks, peers)
        private_xml = signatures.private_key_coverage(checks, peers, proof="xml")
        private_cose = signatures.private_key_coverage(checks, peers, proof="cose")
        if private_paths:
            for label, paths in (("XMLDSig", private_xml), ("COSE", private_cose), ("both", private_paths)):
                print(f"Private key exchange paths ({label}):", sum(row["passed"] for row in paths.values()), "/",
                      sum(row["expected"] for row in paths.values()))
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
            if group and not private_only:
                print(label, ".NET providers:", dict(Counter(chain.from_iterable(group.values()))))
                print(label, "paths:", sum(signature_paths[p]["passed"] for p in group), "/",
                      sum(signature_paths[p]["expected"] for p in group))
        for profile, paths in signature_paths.items():
            if paths["passed"] != paths["expected"]:
                check(f"signatures/coverage/{profile}", False, paths)
    schematron = {}
    if args.suite in ("all", "schematron"):
        try:
            schematron = schematron_suite.exercise(run, check, xsd, args.export, args.case)
        except schematron_suite.UnknownCase as exc:
            parser.error(str(exc))
    calibration_cases = gum_cases = mc_cases = joint_cases = validation_cases = conformity_cases = 0
    decision_cases = joint_decision_cases = rust_decision_cases = 0
    if args.suite in ("all", "metrology"):
        domain_checks.metrology(run, check, positives)
        decision_cases, joint_decision_cases, rust_decision_cases = decision_checks.exercise(
            run, check, xsd, extended, args.export)
        conformity_cases = conformity_checks.exercise(run, check, xsd, extended, args.export)
        validation_cases = validation_checks.exercise(run, check, xsd, extended, args.export)
        joint_cases = joint_checks.exercise(run, check, xsd, extended, args.export)
        mc_cases = domain_checks.monte_carlo(run, check, xsd, extended, args.export)
        gum_cases = domain_checks.gum(run, check, xsd, extended, args.export)
        calibration_cases = domain_checks.calibration(run, check, xsd, extended, args.export)
    mcbor_paths = {}
    cose_net_paths = {}
    cose_ts_paths = {}
    x5chain_paths = {}
    rust = None
    if args.suite in ("all", "rust"):
        rust = rust_suite.exercise(run, check, xsd, extended, args.export, args.seed, Schema(PTB, NET))
    generated = None
    if args.suite in ("all", "generated"):
        generated = generated_suite.exercise(run, check, xsd, extended, args.export, args.seed, args.case,
                                             schema=Schema(PTB, NET))
    uncertainty_cases = 0
    if args.suite in ("all", "uncertainty"):
        uncertainty_cases = uncertainty_suite.exercise(run, check, xsd, args.export)
    resource_cases = 0
    if args.suite in ("all", "resources"):
        resource_cases = resource_suite.exercise(run, check, args.export)
    verification_cases = 0
    if args.suite in ("all", "verification"):
        verification_cases = verification_suite.exercise(run, check, args.export)
    path_summary = {}
    if args.suite in ("all", "paths"):
        path_summary = path_suite.exercise(run, check, xsd, args.export, positives, PTB, NET)
    constraints = {}
    if args.suite in ("all", "constraints"):
        constraints = constraint_suite.exercise(run, check, xsd, args.export, PTB, NET, args.case)
    golden_summary = {}
    if args.suite in ("all", "mcbor", "golden") and args.profile is None:
        probe = next(iter(composite.REGISTRY))
        supported = run(signatures.NET, {probe: ""}, "--providers")[probe]["adapter"]
        if not supported:
            if args.require_pq:
                parser.error("Golden COSE verification requires .NET ML-DSA with --require-pq")
            skipped.append("DCC.NET ML-DSA and dual COSE golden vectors")
        golden_summary = golden.exercise(run, check, xsd, args.export, supported)
        golden_summary["differentialDocuments"] = mcbor_suite.exercise_documents(
            run, check, xsd, content, projection, positives)
    if args.suite in ("all", "mcbor"):
        dotnet_pq, dotnet_slh, mcbor_peers = mcbor_suite.exercise_signatures(
            run, check, args.export, extended, args.profile
        )
        if args.profile is None:
            mcbor_suite.exercise_xmldsig_bridge(run, check, dotnet_pq, dotnet_slh)
            cose_net_paths = mcbor_suite.exercise_cose_net_interop(run, check, dotnet_pq, extended)
            cose_ts_paths = mcbor_suite.exercise_cose_ts_interop(run, check, dotnet_pq, extended)
            x5chain_paths = mcbor_suite.exercise_x5chain_interop(run, check, dotnet_pq, extended)
            mcbor_suite.exercise_x5t_interop(run, check)
        mcbor_paths = mcbor_suite.coverage(checks, mcbor_peers)
        print("mCBOR COSE_Sign paths:", sum(r["passed"] for r in mcbor_paths.values()), "/",
              sum(r["expected"] for r in mcbor_paths.values()))
        if cose_net_paths:
            print("COSE.NET interop paths:", sum(r["passed"] for r in cose_net_paths.values()), "/",
                  sum(r["expected"] for r in cose_net_paths.values()))
        if cose_ts_paths:
            print("@vanaheimr/cose interop paths:", sum(r["passed"] for r in cose_ts_paths.values()), "/",
                  sum(r["expected"] for r in cose_ts_paths.values()))
        if x5chain_paths:
            print("X.509 x5chain COSE_Sign paths:", sum(r["passed"] for r in x5chain_paths.values()), "/",
                  sum(r["expected"] for r in x5chain_paths.values()))
        for profile, row in mcbor_paths.items():
            if row["passed"] != row["expected"]:
                check(f"mcbor-signatures/coverage/{profile}", False, row)
        for profile, row in cose_net_paths.items():
            if row["passed"] != row["expected"]:
                check(f"cose-net-interop/coverage/{profile}", False, row)
        for profile, row in cose_ts_paths.items():
            if row["passed"] != row["expected"]:
                check(f"cose-ts-interop/coverage/{profile}", False, row)
        for spec, row in x5chain_paths.items():
            if row["passed"] != row["expected"]:
                check(f"mcbor-x5chain/coverage/{spec}", False, row)

    failed = sum(c["status"] == "fail" for c in checks)
    known = sum(c["status"] == "known" for c in checks)
    mutations_valid = {k: expected for k, (_, expected) in cases.items() if k.startswith("mut-")}
    ptb_summary = "raw PTB" if args.raw_ptb else f"{len(upstream)} upstream deviations before adaptation"
    semantic = f"Schematron vectors {len(schematron['cases'])} | " if schematron else ""
    if rust:
        semantic += (f"Rust XML and CBOR vectors {rust['readings']}, D-SI documents {rust['quantities']['documents']}, "
                     f"full certificates {rust['documents']['documents']}, GUM models {rust['gum']} | ")
    if generated:
        semantic += f"Generated cases {generated['cases']}, {generated['mutations']} mutations, "
        semantic += f"{generated['signedCases']} signed (seed {args.seed}), {generated['regressions']} fixed regressions | "
    if uncertainty_cases:
        semantic += f"Uncertainty cases {uncertainty_cases} | "
    if resource_cases:
        semantic += f"Resource cases {resource_cases} | "
    if verification_cases:
        semantic += f"Verification cases {verification_cases} | "
    if path_summary:
        semantic += (f"XSD edges {path_summary['reachedEdges']}/{path_summary['edges']} | "
                     f"Observed paths {path_summary['observedPaths']} | ")
    if constraints:
        semantic += f"XSD constraints {constraints['cases']} cases / {constraints['documents']} documents | "
    if golden_summary:
        golden_summary["checks"] = sum(c["name"].startswith(("golden/", "differential/", "mcbor-dcc/wire-identical/"))
                                       for c in checks)
        semantic += (f"Golden documents {golden_summary['documents']} | Golden COSE {golden_summary['cose']} | "
                     f"Differential documents {golden_summary['differentialDocuments']} | ")
    if gum_cases:
        semantic += f"GUM vectors {gum_cases} | Monte Carlo vectors {mc_cases} | Joint Monte Carlo vectors {joint_cases} | "
        semantic += f"GUM validation vectors {validation_cases} | Conformity vectors {conformity_cases} | "
        semantic += f"Decision vectors {decision_cases} | Joint decision vectors {joint_decision_cases} | "
    if args.suite == "schematron":
        summary = (f"DCC {VERSION} | {semantic}documents with profile differences beyond version "
                   f"{len(schematron['differencesBeyondVersion'])} | {len(checks)} checks | {failed} unexpected failures")
    elif args.suite == "rust":
        summary = (f"DCC {VERSION} | {semantic}{len(checks)} checks | {known} known deviations | "
                   f"{ptb_summary} | {len(skipped)} skipped groups | {failed} unexpected failures")
    else:
        summary = (f"DCC {VERSION} | {args.suite} | {semantic}{len(cases)} XML vectors | {len(mutations_valid)} mutations "
                   f"({sum(mutations_valid.values())} valid) | {len(checks)} checks | "
                   f"{known} known deviations | {ptb_summary} | "
                   f"{len(skipped)} skipped groups | {failed} unexpected failures")
    print(summary)
    revisions = {p.name: subprocess.check_output(["git", "-C", str(p), "rev-parse", "HEAD"],
                                                text=True).strip()
                 for p in Path("libs").iterdir() if (p / ".git").exists()}
    findings = Counter(c["finding"] for c in checks if c["finding"])
    report = dict(summary=summary, revisions=revisions, strict=args.strict, findings=findings, skipped=skipped,
                  calibrationCases=calibration_cases, gumCases=gum_cases, monteCarloCases=mc_cases,
                  jointCases=joint_cases, validationCases=validation_cases, conformityCases=conformity_cases,
                  decisionCases=decision_cases, jointDecisionCases=joint_decision_cases, schematron=schematron,
                  rustDecisionCases=rust_decision_cases,
                  rawPtb=args.raw_ptb, upstreamDeviations=upstream, golden=golden_summary, xsdPaths=path_summary,
                  xsdConstraints=constraints, verificationCases=verification_cases, rust=rust,
                  resourceCases=resource_cases, uncertaintyCases=uncertainty_cases, generated=generated,
                  signaturePaths=signature_paths, mcborSignaturePaths=mcbor_paths,
                  coseNetInteropPaths=cose_net_paths, coseTsInteropPaths=cose_ts_paths,
                  x5chainInteropPaths=x5chain_paths, privateKeyPaths=private_paths,
                  privateKeyXmlPaths=private_xml, privateKeyCosePaths=private_cose,
                  signaturePeers=peers, compositeProviders=providers,
                  slhProviders=slh_providers, hashSlhProviders=hash_slh_providers, hashMlProviders=hash_ml_providers,
                  expectedValid={k: expected for k, (_, expected) in cases.items()}, checks=checks)
    (results / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    return int(bool(failed or (args.strict and known)))


if __name__ == "__main__":
    sys.exit(main())
