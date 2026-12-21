"""Joint Monte Carlo checks against the projection oracle and across D-SI implementations."""
import json
from decimal import Decimal, InvalidOperation
from pathlib import Path

from lxml import etree as ET

from vectors import SI
from vectors.joint import vectors, reference


def matches(actual, target):
    if type(actual) is not type(target):
        return False
    if isinstance(target, dict):
        return actual.keys() == target.keys() and all(matches(actual[k], v) for k, v in target.items())
    if isinstance(target, list):
        return len(actual) == len(target) and all(matches(x, y) for x, y in zip(actual, target))
    if not isinstance(target, str) or actual == target:
        return actual == target
    try:
        x, y = Decimal(actual), Decimal(target)
    except InvalidOperation:
        return False
    if not x.is_finite() or not y.is_finite():
        return False
    # Short terminating decimals (including zero) must be exact. Allow rounding
    # of non-terminating results at the .NET decimal precision and scale limits.
    if len(y.as_tuple().digits) <= 28 and y.as_tuple().exponent >= -28:
        return x == y
    return abs(x - y) <= max(Decimal("5e-29"), abs(y) * Decimal("1e-25"))


def product(a, b):
    if r"\one" in (a, b):
        return b if a == r"\one" else a
    return a + (r"\tothe{2}" if a == b else b)


def exercise(run, check, xsd, extended, export):
    requests, expected, outgoing, wire, browser = {}, {}, {}, {}, {}
    for key, request, invalid in vectors(extended):
        if key in requests:
            raise ValueError(f"Duplicate joint vector {key}")
        requests[key] = json.dumps(request)
        expected[key] = dict(rejected=True) if invalid else reference(request)
        if "units" in request:
            units = request["units"]
            wire[key] = {k: expected[key][k] for k in ("estimates", "covariance", "region", "probability", "k")}
            wire[key].update(units=units, products=[[product(a, b) for b in units] for a in units])
            for fmt in ("compact", "structured"):
                outgoing[f"{fmt}/{key}"] = json.dumps(dict(request, format=fmt))

    for writer, reader in (("DCC.NET", "DCC.TS"), ("DCC.TS", "DCC.NET")):
        for key, result in run(writer, requests, "--joint").items():
            path = f"joint/{writer}/{key}"
            check(path, matches(result, expected[key]), (expected[key], result))
            if export and writer == "DCC.TS":
                browser[path] = dict(input=requests[key], expected=result)

        incoming = {}
        for name, result in run(writer, outgoing, "--joint").items():
            path = f"joint/{writer}/export/{name}"
            xml = result.get("xml")
            if not xml:
                check(path, False, result)
                continue
            root = ET.fromstring(xml.encode())
            verdict = xsd.validate_tree(root)
            tag = "realListXMLList" if name.startswith("compact/") else "realList"
            check(path, root.tag == SI + tag and verdict.is_valid, verdict.errors or root.tag)
            incoming[name] = json.dumps(dict(xml=xml))
        for name, result in run(reader, incoming, "--joint").items():
            path = f"joint/{writer}->{reader}/{name}"
            target = wire[name.split("/")[1]]
            check(path, matches(result, target), (target, result))
            if export and reader == "DCC.TS":
                browser[path] = dict(input=incoming[name], expected=result)
            if export and writer == "DCC.TS":
                browser[f"joint/browser->DCC.NET/{name}"] = dict(input=outgoing[name], expected=result)
    if export:
        Path("results/joint.json").write_text(json.dumps(browser, indent=2), encoding="utf8")
    return len(requests)
