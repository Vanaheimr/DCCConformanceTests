"""Cross-check GUM validation and exchange D-SI predictions and empirical intervals."""
import json
from decimal import Decimal, localcontext
from pathlib import Path

from lxml import etree as ET

from suite.metrology.numeric_checks import matches
from vectors import SI
from vectors.validation import reference, vectors


def reading_matches(root, kind, request, expected):
    mu = root.find(".//" + SI + kind)
    if root.tag != SI + "real" or root.findtext(SI + "unit") != r"\volt" or mu is None:
        return False
    value = request["estimate"]
    fields = dict(coverageProbability=request["probability"])
    if kind == "expandedMU":
        with localcontext() as ctx:
            ctx.prec = 78
            expanded = Decimal(expected["comparison"]["gumUpper"]) - Decimal(value)
        fields.update(valueExpandedMU=str(expanded), coverageFactor=request["k"])
    elif "mc" in expected:
        mc = expected["mc"]
        value = mc["mean"]
        fields.update(valueStandardMU=mc["u"], intervalMin=mc["lower"], intervalMax=mc["upper"])
    else:
        fields.update(valueStandardMU=request["u"], intervalMin=request["bounds"][0], intervalMax=request["bounds"][1])
    return matches(root.findtext(SI + "value"), value) and all(
        matches(mu.findtext(SI + k), v) for k, v in fields.items())


def exercise(run, check, xsd, extended, export):
    requests, expected, captures, browser = {}, {}, {}, {}
    for key, request, invalid in vectors(extended):
        if key in requests:
            raise ValueError(f"Duplicate validation case {key}")
        requests[key] = json.dumps(request)
        expected[key] = dict(rejected=True) if invalid else reference(request)
        if request.get("capture"):
            captures[key] = request

    peers = ("DCC.NET", "DCC.TS", "DCC.RS")
    for writer in peers:
        incoming = {}
        for key, result in run(writer, requests, "--validation").items():
            path = f"validation/{writer}/{key}"
            if export and writer == "DCC.TS":
                browser[path] = dict(input=requests[key], expected=dict(result))
            if key in captures:
                request = captures[key]
                pair = dict(digits=request["digits"])
                for field, kind in (("gumXml", "expandedMU"), ("xml", "coverageIntervalMU")):
                    xml = result.pop(field, None)
                    if not xml:
                        check(f"{path}/{kind}", False, "Missing D-SI document")
                        continue
                    root = ET.fromstring(xml.encode())
                    verdict = xsd.validate_tree(root)
                    check(f"{path}/{kind}", verdict.is_valid and reading_matches(root, kind, request, expected[key]),
                          verdict.errors or xml)
                    pair[field] = xml
                if "xml" in pair and "gumXml" in pair:
                    incoming[key] = json.dumps(pair)
            check(path, matches(result, expected[key]), (expected[key], result))

        # Transfer both quantities without model or convergence metadata. The receiver
        # can compare endpoints but cannot infer a validation status from these XML files.
        for reader in peers:
            if writer == reader:
                continue
            for key, result in run(reader, incoming, "--validation").items():
                path = f"validation/{writer}->{reader}/{key}"
                target = dict(comparison=expected[key]["comparison"])
                check(path, matches(result, target), (target, result))
                if export and reader == "DCC.TS":
                    browser[path] = dict(input=incoming[key], expected=result)
                if export and writer == "DCC.TS":
                    browser[f"validation/browser->{reader}/{key}"] = dict(input=requests[key], expected=result)

    if export:
        Path("results/validation.json").write_text(json.dumps(browser, indent=2), encoding="utf8")
        Path("results/wasm-validation.json").write_text(json.dumps(expected), encoding="utf8")
    return len(requests)
