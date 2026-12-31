"""Evaluate live WebAssembly results against the exported independent Python oracles."""
import json
import sys
from decimal import Decimal
from pathlib import Path

from lxml import etree as ET

from suite.metrology.decision_checks import inspect
from vectors.joint_conformity import inside
from suite.metrology.conformity_checks import agrees, reading_matches as conformity_reading
from suite.metrology.validation_checks import reading_matches as validation_reading
from suite.metrology.domain_checks import (calibration_table_matches, curve_matches, gum_matches, matrix_matches,
                                            matches as exact, monte_carlo_matches)
from suite.metrology.numeric_checks import matches
from vectors import SI, conformity, validation


def verify(group, observations, oracle, *, native=None, xsd=None):
    joint = group == "joint"
    compare = matches if joint else monte_carlo_matches
    errors = []
    exchanges = 0
    outgoing, targets = {}, {}
    if observations.keys() != oracle["expected"].keys():
        errors.append(f"{group}: missing or unexpected cases")
    for key, target in oracle["expected"].items():
        actual = observations.get(key, {})
        if not compare(actual.get("result", {}), target):
            errors.append(f"{group}/Wasm/{key}: {str(actual)[:320]}")
        wire = {}
        if joint and key in oracle["wire"]:
            wire = dict.fromkeys(("compact", "structured"), oracle["wire"][key])
        if not joint and key in oracle["samples"]:
            try:
                root = ET.fromstring(actual["xml"].encode())
                values = list(map(Decimal, root.findtext(SI + "valueXMLList", "").split()))
                if values != list(map(Decimal, oracle["samples"][key])):
                    errors.append(f"mc/Wasm/{key}: sample order or values")
            except (KeyError, ET.XMLSyntaxError):
                errors.append(f"mc/Wasm/{key}: missing sample XML")
            wire = dict(sample=target, interval={k: v for k, v in target.items() if k not in ("trials", "interval")})
        for direction in ("Wasm->TS", "TS->Wasm", "NET->Wasm"):
            for kind, expected in wire.items():
                name = f"{direction}/{kind}"
                observed = actual.get("exchange", {}).get(name, {})
                if not compare(observed, expected):
                    errors.append(f"{group}/{name}/{key}: {str(observed)[:320]}")
                else:
                    exchanges += 1
        if native is not None:
            for kind, expected in wire.items():
                name = f"{group}/Wasm->NET/{kind}/{key}"
                field = {"sample": "xml", "interval": "resultXml"}.get(kind, kind + "Xml")
                xml = actual.get(field)
                if not xml or not xsd.validate_tree(ET.fromstring(xml.encode())).is_valid:
                    errors.append(name + ": missing or invalid D-SI XML")
                    continue
                request = {"resultXml" if kind == "interval" else "xml": xml}
                if kind == "sample":
                    request.update(probability=target["probability"], interval=target["interval"])
                outgoing[name] = json.dumps(request)
                targets[name] = expected
    if outgoing:
        received = native("DCC.NET", outgoing, "--" + group)
        for name, target in targets.items():
            if compare(received.get(name, {}), target):
                exchanges += 1
            else:
                errors.append(f"{name}: {str(received.get(name))[:320]}")
    return dict(cases=len(observations), exchanges=exchanges, errors=errors)


def verify_assessment(group, observations, oracle, *, native=None, xsd=None):
    validating = group == "validation"
    source = validation if validating else conformity
    inputs = {key: request for key, request, _ in source.vectors(True)}
    errors, exchanges = [], 0
    outgoing, targets = {}, {}
    if observations.keys() != oracle.keys():
        errors.append(f"{group}: missing or unexpected cases")
    for key, target in oracle.items():
        spec = inputs[key]
        actual = observations.get(key, {})
        result = actual.get("result", {})
        if not agrees(result, target, spec.get("kind")):
            errors.append(f"{group}/Wasm/{key}: {str(result)[:320]}")
        if not matches(result, actual.get("peer")):
            errors.append(f"{group}/Wasm-vs-TS/{key}: {str(actual.get('peer'))[:320]}")
        if not spec.get("capture"):
            continue
        expected = dict(comparison=target["comparison"]) if validating else target
        for direction in ("Wasm->TS", "TS->Wasm", "NET->Wasm"):
            observed = actual.get("exchange", {}).get(direction, {})
            if matches(observed, expected):
                exchanges += 1
            else:
                errors.append(f"{group}/{direction}/{key}: {str(observed)[:320]}")
        if native is None:
            continue
        name = f"{group}/Wasm->NET/{key}"
        fields = ("digits",) if validating else ("kind", "tolerance", "acceptance", "guard", "unit")
        request = {k: spec[k] for k in fields if k in spec}
        if spec.get("kind") == "samples":
            request["measured"] = spec["measured"]
        for field in (("xml", "gumXml") if validating else ("xml",)):
            xml = actual.get(field)
            root = ET.fromstring(xml.encode()) if xml else None
            kind = "expandedMU" if field == "gumXml" else "coverageIntervalMU"
            if (root is None or not xsd.validate_tree(root).is_valid or
                    not (validation_reading(root, kind, spec, target) if validating else conformity_reading(root, spec))):
                errors.append(f"{name}/{field}: missing, invalid or changed D-SI values")
                break
            request[field] = xml
        else:
            outgoing[name] = json.dumps(request)
            targets[name] = expected
    if outgoing:
        received = native("DCC.NET", outgoing, "--" + group)
        for name, target in targets.items():
            if matches(received.get(name, {}), target):
                exchanges += 1
            else:
                errors.append(f"{name}: {str(received.get(name))[:320]}")
    return dict(cases=len(observations), exchanges=exchanges, errors=errors)


def verify_models(group, observations, oracle, *, native=None, xsd=None):
    """Both browser implementations must independently reproduce the source oracle."""
    gum = group == "gum"
    errors, exchanges = [], 0
    outgoing, targets = {}, {}
    if observations.keys() != oracle.keys():
        errors.append(f"{group}: missing or unexpected cases")

    def compare(key, result, target, importing=False):
        if gum:
            return gum_matches(result, target)
        return (curve_matches(key, result, target) and
                (not importing or exact(result.get("received"), target["corrected"])))

    for key, case in oracle.items():
        spec, target = case[:2]
        actual = observations.get(key, {})
        for field in ("result", "peer"):
            result = actual.get(field, {})
            if not compare(key, result, target):
                errors.append(f"{group}/{field}/{key}: {str(result)[:320]}")
        transfer = ("covariance" in spec and "rejected" not in target) if gum else case[2]
        if not transfer:
            continue
        for fmt in ("compact", "structured"):
            for direction in ("Wasm->TS", "TS->Wasm", "NET->Wasm"):
                label = f"{direction}/{fmt}"
                observed = actual.get("exchange", {}).get(label, {})
                if compare(key, observed, target, True):
                    exchanges += 1
                else:
                    errors.append(f"{group}/{label}/{key}: {str(observed)[:320]}")
            if native is None:
                continue
            name = f"{group}/Wasm->NET/{fmt}/{key}"
            request = actual.get("exports", {}).get(fmt, {})
            if gum:
                xml = request.get("xml")
                valid = xml and matrix_matches(ET.fromstring(xml.encode()), fmt, spec, xsd)
                valid = valid and not ({"covariance", "correlations", "uncertainties"} & request.keys())
            else:
                wire = request.get("transfer", {})
                valid = not ({"reference", "indicated", "live"} & request.keys())
                for field in ("reference", "indicated"):
                    xml = wire.get(field + "Xml")
                    root = ET.fromstring(xml.encode()) if xml else None
                    valid = (valid and root is not None and xsd.validate_tree(root).is_valid and
                             calibration_table_matches(root, fmt, spec[field]))
                valid = valid and all(wire.get(k, "").lower().startswith("d9acdc") for k in ("liveHex", "correctedHex"))
            if not valid:
                errors.append(name + ": missing or changed wire data")
                continue
            outgoing[name] = json.dumps(request)
            targets[name] = (key, target)
    if outgoing:
        received = native("DCC.NET", outgoing, "--gum" if gum else "--curve")
        for name, (key, target) in targets.items():
            if compare(key, received.get(name, {}), target, True):
                exchanges += 1
            else:
                errors.append(f"{name}: {str(received.get(name))[:320]}")
    return dict(cases=len(observations), exchanges=exchanges, errors=errors)


def verify_decisions(group, observations, oracle, *, native, xsd):
    """Check every live result and cross-read complete documents in both formats."""
    errors, outgoing, targets = [], {}, {}
    exchanges = 0
    if observations.keys() != oracle.keys():
        errors.append(f"{group}: missing or unexpected cases")
    for key, (request, target) in oracle.items():
        row = observations.get(key, {})
        for reader in ("result", "peer"):
            if row.get(reader) != target:
                errors.append(f"{group}/{reader}/{key}: {str(row.get(reader))[:300]} != {target}")
        if not request.get("capture") or target.get("rejected"):
            if target.get("valid") and not target["errors"] and row.get("binary") != target:
                errors.append(f"{group}/Wasm/mutation/hex/{key}")
            if row.get("exports") or row.get("exchange"):
                errors.append(f"{group}/unexpected output/{key}")
            continue

        direct = target["statuses"]
        if "joint" in request:
            source = ET.fromstring(request["xml"].encode())
            values = [node.text for node in source.iter(SI + "value")]
            direct = dict(accepted=target["statuses"] == ["pass"], convention=target["convention"],
                          conforms=inside(request["joint"]["tolerance"], values))
        if row.get("direct") != direct:
            errors.append(f"{group}/Wasm/direct/{key}: {row.get('direct')} != {direct}")
        export = row.get("exports", {})
        if (not export.get("xml") or not export.get("hex") or export != row.get("peerExports")
                or export != row.get("netExports")
                or not inspect(export["xml"], request, target, xsd)):
            errors.append(f"{group}/Wasm/certificate/{key}")
            continue
        rule = {k: v for k, v in request.items() if k not in ("capture", "xml")}
        for wire in ("xml", "hex"):
            for path in ("Wasm->TS", "TS->Wasm", "NET->Wasm"):
                label = f"{path}/{wire}"
                if row.get("exchange", {}).get(label) != target:
                    errors.append(f"{group}/{label}/{key}")
                else:
                    exchanges += 1
            name = f"{group}/Wasm->NET/{wire}/{key}"
            outgoing[name] = json.dumps(rule | {wire: export[wire]})
            targets[name] = target
    if outgoing:
        received = native("DCC.NET", outgoing, "--decision")
        for name, target in targets.items():
            if received.get(name) == target:
                exchanges += 1
            else:
                errors.append(f"{name}: {str(received.get(name))[:300]}")
    return dict(cases=len(observations), exchanges=exchanges, errors=errors)


if __name__ == "__main__":
    from suite.cli import run, validator
    schema = validator()
    data = json.load(sys.stdin)
    checks = {"decisions": verify_decisions, "gum": verify_models, "calibration": verify_models,
              "mc": verify, "joint": verify, "validation": verify_assessment, "conformity": verify_assessment}
    print(json.dumps({group: check(group, data[group], json.loads(
        Path(f"results/wasm-{group}.json").read_text(encoding="utf8")), native=run, xsd=schema)
        for group, check in checks.items()}))
