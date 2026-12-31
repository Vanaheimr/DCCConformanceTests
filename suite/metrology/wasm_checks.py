"""Evaluate live WebAssembly results against the exported independent Python oracles."""
import json
import sys
from decimal import Decimal
from pathlib import Path

from lxml import etree as ET

from suite.metrology.domain_checks import monte_carlo_matches
from suite.metrology.numeric_checks import matches
from vectors import SI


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


if __name__ == "__main__":
    from suite.cli import run, validator
    schema = validator()
    data = json.load(sys.stdin)
    print(json.dumps({group: verify(group, data[group], json.loads(
        Path(f"results/wasm-{group}.json").read_text(encoding="utf8")), native=run, xsd=schema)
        for group in ("mc", "joint")}))
