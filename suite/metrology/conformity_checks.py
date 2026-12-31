"""JCGM 106 probability, risk and D-SI exchange checks."""
import json
from decimal import Decimal
from pathlib import Path

from lxml import etree as ET

from suite.metrology.numeric_checks import matches
from vectors import SI
from vectors.conformity import reference, vectors


def agrees(actual, expected, kind):
    if kind != "global" or "rejected" in expected:
        return matches(actual, expected)
    # The independent process integrator uses binary64 conditional probabilities.
    # The libraries must still agree with each other at every reported digit.
    return actual.keys() == expected.keys() and all(
        isinstance(actual[k], str) and Decimal(actual[k]).is_finite()
        and 0 <= Decimal(actual[k]) <= 1
        and abs(Decimal(actual[k]) - Decimal(v)) <= Decimal("1e-15")
        for k, v in expected.items())


def reading_matches(root, request):
    kind = request["kind"]
    if kind == "samples":
        valid = (root.tag == SI + "realListXMLList" and root.findtext(SI + "unitXMLList") == request["unit"]
                 and matches(root.findtext(SI + "valueXMLList", "").split(), request["samples"]))
    else:
        choice = "coverageIntervalMU" if kind == "interval" else kind + "MU"
        mu = root.find(".//" + SI + choice)
        valid = (root.tag == SI + "real" and root.findtext(SI + "unit") == request["unit"]
                 and matches(root.findtext(SI + "value"), request["measured"])
                 and mu is not None)
        if valid and kind == "interval":
            valid = all(matches(mu.findtext(SI + tag), request[field]) for tag, field in (
                ("valueStandardMU", "u"), ("intervalMin", "minimum"), ("intervalMax", "maximum"), ("coverageProbability", "p")))
        elif valid:
            valid = (mu.findtext(SI + "distribution") == "normal" and
                     matches(mu.findtext(SI + ("valueExpandedMU" if kind == "expanded" else "valueStandardMU")),
                             request["u"]) and
                     (kind != "expanded" or matches(mu.findtext(SI + "coverageFactor"), request["k"])))
    return valid


def exercise(run, check, xsd, extended, export):
    inputs, expected, browser, previous = {}, {}, {}, {}
    for key, request, invalid in vectors(extended):
        if key in inputs:
            raise ValueError(f"Duplicate conformity case {key}")
        inputs[key] = request
        expected[key] = dict(rejected=True) if invalid else reference(request)
    requests = {k: json.dumps(v) for k, v in inputs.items()}
    peers = ("DCC.NET", "DCC.TS", "DCC.RS")
    for writer in peers:
        incoming = {}
        for key, result in run(writer, requests, "--conformity").items():
            path = f"conformity/{writer}/{key}"
            if export and writer == "DCC.TS":
                browser[path] = dict(input=requests[key], expected=dict(result))
            request = inputs[key]
            kind = request["kind"]
            if request.get("capture"):
                xml = result.pop("xml", None)
                if not xml:
                    check(path + "/export", False, result)
                    continue
                root = ET.fromstring(xml.encode())
                verdict = xsd.validate_tree(root)
                # The specification and decision rule belong to the assessor.
                # Send only the D-SI document for the measurement and its uncertainty.
                pair = {k: v for k, v in request.items() if k in ("kind", "tolerance", "acceptance", "guard", "unit")}
                if kind == "samples":
                    pair["measured"] = request["measured"]
                valid = reading_matches(root, request)
                check(path + "/export", verdict.is_valid and valid, verdict.errors or xml)
                incoming[key] = json.dumps(dict(pair, xml=xml))
            check(path, agrees(result, expected[key], kind), (expected[key], result))
            if key in previous:
                peer = "" if writer == "DCC.TS" else f"DCC.NET->{writer}/"
                check(f"conformity/interop/{peer}{key}", matches(result, previous[key]), (previous[key], result))
            else:
                previous[key] = result

        for reader in peers:
            if writer == reader:
                continue
            for key, result in run(reader, incoming, "--conformity").items():
                path = f"conformity/{writer}->{reader}/{key}"
                check(path, matches(result, expected[key]), (expected[key], result))
                if export and reader == "DCC.TS":
                    browser[path] = dict(input=incoming[key], expected=result)
                if export and writer == "DCC.TS":
                    browser[f"conformity/browser->{reader}/{key}"] = dict(input=requests[key], expected=result)

    if export:
        Path("results/conformity.json").write_text(json.dumps(browser, indent=2), encoding="utf8")
        Path("results/wasm-conformity.json").write_text(json.dumps(expected), encoding="utf8")
    return len(requests)
