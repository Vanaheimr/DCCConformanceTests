"""Focused PTB rule checks and exact numeric reference cases."""
import json
from copy import deepcopy
from decimal import Decimal
from pathlib import Path

from lxml import etree as ET

from vectors import DCC, SI, READINGS
from vectors.calibration import vectors


def schematron(check, xsd):
    from dcclib.validation import SchematronValidator

    # Compile the pinned source. Its pre-generated .svrl uses different rule text.
    schema = Path("libs/dcclib/src/dcclib/validation/schema/dcc.sch")
    validator = SchematronValidator.from_file(str(schema))
    base = ET.parse("vectors/certificate.xml").getroot()
    base.find(".//" + DCC + "release").text = "v1.0"
    base.find(".//" + DCC + "quantity").set("refId", "meter")
    for mode, expected in [
        ("global", []), ("local", []), ("missing-method", ["usedMethods"]),
        ("missing-condition", ["influenceConditions"]), ("bad-release", ["release"]),
        ("both-missing", ["usedMethods", "influenceConditions"]),
    ]:
        doc = deepcopy(base)
        group = doc.find(".//" + DCC + "measurementResult")
        quantity = doc.find(".//" + DCC + "quantity")
        if mode == "bad-release":
            doc.find(".//" + DCC + "release").text = "1.0"
        for field, omitted, label in [("usedMethod", "missing-method", "DC comparison"),
                                      ("influenceCondition", "missing-condition", "Room temperature")]:
            if mode in (omitted, "both-missing"):
                continue
            container = ET.Element(DCC + field + "s")
            item = ET.SubElement(container, DCC + field)
            ET.SubElement(ET.SubElement(item, DCC + "name"), DCC + "content").text = label
            if mode == "local":
                quantity.append(container)
            else:
                group.find(DCC + "results").addprevious(container)

        verdict = xsd.validate_tree(doc)
        check(f"schematron/{mode}/xsd", verdict.is_valid, verdict.errors)
        findings = validator.validate_tree(doc).findings
        errors = []
        for finding in findings:
            if finding.role != "error":
                continue
            if finding.test.startswith("count(dcc:usedMethods)"):
                errors.append("usedMethods")
            elif finding.test.startswith("count(dcc:influenceConditions)"):
                errors.append("influenceConditions")
            elif "release" in finding.location:
                errors.append("release")
            else:
                errors.append(finding.test)
        check(f"schematron/{mode}/errors", sorted(errors) == sorted(expected), errors)
        software = [f for f in findings if f.test.startswith("count(dcc:usedSoftware)")]
        check(f"schematron/{mode}/software", [f.role for f in software] == ["warning"], software)


def metrology(run, check, docs):
    # Independent base-unit results. Null means the conversion must reject that dimension.
    expected = {
        "dc-voltage": ("volts", "800"), "reverse-current": ("amperes", "-12.345"),
        "zero-current": ("amperes", "0"), "active-power": ("watts", "1456.7"),
        "kilowatt": ("watts", "22500"), "milli-volt": ("volts", "-0.000007"),
        "small-current": ("amperes", "1e-28"), "beyond-js-integer": ("volts", "9007199254740993"),
        "frequency": (None, None), "resistance": (None, None), "temperature": (None, None),
        "duration": (None, None), "length": (None, None),
    }
    if expected.keys() != READINGS.keys():
        raise ValueError("Missing physical conversion expectation")
    for reader in ("DCC.NET", "DCC.TS"):
        inputs = {k: v for k, v in docs.items() if k in expected}
        for key, result in run(reader, inputs, "--units").items():
            dimension, value = expected[key]
            for field in ("volts", "amperes", "watts"):
                observed = result.get(field)
                valid = (observed is not None and Decimal(observed) == Decimal(value)
                         if dimension == field else observed is None)
                check(f"units/{reader}/{key}/{field}", field in result and valid, result)


def matches(actual, expected, tolerance=Decimal(0)):
    if isinstance(expected, dict):
        return (isinstance(actual, dict) and actual.keys() == expected.keys() and
                all(matches(actual[key], value, tolerance) for key, value in expected.items()))
    if type(actual) is not type(expected):
        return False
    if isinstance(expected, str) and expected not in ("unit", "points", "range", "limit"):
        try:
            number = Decimal(actual)
            return number.is_finite() and abs(number - Decimal(expected)) <= tolerance
        except ArithmeticError:
            return False
    return actual == expected


def calibration(run, check, xsd, extended, export):
    cases = {}
    for key, request, expected, exchange in vectors(extended):
        if key in cases:
            raise ValueError(f"Duplicate calibration vector {key}")
        cases[key] = (request, expected, exchange)
    browser = {}
    peers = ("DCC.NET", "DCC.TS")

    def verify(path, key, result, request, importing=False):
        expected = cases[key][1]
        # All terminating cases, including 1e-28 A, must match exactly.
        tolerance = Decimal("1e-26") if key in ("irrational", "non-terminating") else Decimal(0)
        observed = {k: v for k, v in result.items() if k not in ("transfer", "received")}
        check(path, matches(observed, expected, tolerance), (expected, observed))
        if importing:
            check(path + "/corrected-cbor", matches(result.get("received"), expected["corrected"]), result.get("received"))
        if export and path.startswith(("calibration/DCC.TS/", "calibration/DCC.NET->DCC.TS/")):
            browser[path] = dict(input=request, expected=result)

    for writer, reader in (peers, peers[::-1]):
        requests = {k: json.dumps(row[0]) for k, row in cases.items()}
        for key, result in run(writer, requests, "--curve").items():
            verify(f"calibration/{writer}/{key}", key, result, requests[key])

        outgoing = {f"{fmt}/{k}": json.dumps(dict(request, format=fmt))
                    for k, (request, _, exchange) in cases.items() if exchange
                    for fmt in ("compact", "structured")}
        incoming = {}
        for name, result in run(writer, outgoing, "--curve").items():
            fmt, key = name.split("/")
            path = f"calibration/{writer}/export/{name}"
            wire = result.get("transfer")
            if not wire:
                check(path, False, result)
                continue
            tag = SI + ("realListXMLList" if fmt == "compact" else "realList")
            for field in ("referenceXml", "indicatedXml"):
                table = ET.fromstring(wire[field].encode())
                verdict = xsd.validate_tree(table)
                check(f"{path}/{field}", table.tag == tag and verdict.is_valid, verdict.errors or table.tag)
            for field in ("liveHex", "correctedHex"):
                check(f"{path}/{field}", wire[field].lower().startswith("d9acdc"), wire[field])
            # Do not pass the source vectors, live text or expected values to the receiving library.
            options = {k: v for k, v in cases[key][0].items() if k not in ("reference", "indicated", "live")}
            incoming[name] = json.dumps(dict(options, transfer=wire))

        for name, result in run(reader, incoming, "--curve").items():
            key = name.split("/")[1]
            verify(f"calibration/{writer}->{reader}/{name}", key, result, incoming[name], True)
    if export:
        Path("results/calibration.json").write_text(json.dumps(browser, indent=2), encoding="utf8")
    return len(cases)
