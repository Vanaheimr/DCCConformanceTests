"""Cross-check GUM validation and exchange D-SI predictions and empirical intervals."""
import json
from pathlib import Path

from lxml import etree as ET

from suite.metrology.numeric_checks import matches
from vectors import SI
from vectors.validation import reference, vectors


def exercise(run, check, xsd, extended, export):
    requests, expected, captures, browser = {}, {}, {}, {}
    for key, request, invalid in vectors(extended):
        if key in requests:
            raise ValueError(f"Duplicate validation case {key}")
        requests[key] = json.dumps(request)
        expected[key] = dict(rejected=True) if invalid else reference(request)
        if request.get("capture"):
            captures[key] = request

    for writer, reader in (("DCC.NET", "DCC.TS"), ("DCC.TS", "DCC.NET")):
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
                    mu = root.find(".//" + SI + kind)
                    check(f"{path}/{kind}", verdict.is_valid and root.tag == SI + "real"
                          and root.findtext(SI + "unit") == r"\volt" and mu is not None
                          and matches(mu.findtext(SI + "coverageProbability"), request["probability"]),
                          verdict.errors or xml)
                    pair[field] = xml
                if "xml" in pair and "gumXml" in pair:
                    incoming[key] = json.dumps(pair)
            check(path, matches(result, expected[key]), (expected[key], result))

        # Transfer both quantities without model or convergence metadata. The receiver
        # can compare endpoints but cannot infer a validation status from these XML files.
        for key, result in run(reader, incoming, "--validation").items():
            path = f"validation/{writer}->{reader}/{key}"
            target = dict(comparison=expected[key]["comparison"])
            check(path, matches(result, target), (target, result))
            if export and reader == "DCC.TS":
                browser[path] = dict(input=incoming[key], expected=result)
            if export and writer == "DCC.TS":
                browser[f"validation/browser->DCC.NET/{key}"] = dict(input=requests[key], expected=result)

    if export:
        Path("results/validation.json").write_text(json.dumps(browser, indent=2), encoding="utf8")
    return len(requests)
