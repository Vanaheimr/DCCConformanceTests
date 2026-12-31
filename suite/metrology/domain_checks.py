"""Exact numeric reference cases for physical units and calibration."""
from itertools import chain
import json
from decimal import Decimal
from pathlib import Path

from lxml import etree as ET

from vectors import SI, READINGS
from vectors.calibration import vectors
from vectors.gum import vectors as gum_vectors
from vectors.gum_budget import vectors as budget_vectors
from vectors.monte_carlo import vectors as mc_vectors, reference as mc_reference


def metrology(run, check, docs, readers=("DCC.NET", "DCC.TS")):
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
    for reader in readers:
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


def budget_matches(actual, target, field=""):
    """Exact k, table row, diagonal and cross terms. Allow Decimal rounding only where necessary."""
    if type(actual) is not type(target):
        return False
    if isinstance(target, dict):
        return actual.keys() == target.keys() and all(budget_matches(actual[k], v, k) for k, v in target.items())
    if isinstance(target, list):
        return len(actual) == len(target) and all(budget_matches(a, b, field) for a, b in zip(actual, target))
    if not isinstance(target, str) or target == "INF":
        return actual == target
    tolerance = Decimal(0)
    if field in ("standard", "expanded", "signed", "effective", "fraction", "correlation"):
        number = Decimal(target)
        if number.as_tuple().exponent < -28 or len(number.as_tuple().digits) > 28:
            tolerance = max(Decimal("5e-29"), abs(number) * Decimal("1e-28"))
    return matches(actual, target, tolerance)


def gum_matches(result, expected):
    """Check moments exactly. Allow rounding only on irrational or out-of-precision square roots."""
    if "budget" in expected:
        return budget_matches(result, expected)
    if "rejected" in expected:
        return result == expected and result.get("rejected") is True
    if result.keys() != expected.keys():
        return False

    def close(actual, target):
        if isinstance(target, list):
            return isinstance(actual, list) and len(actual) == len(target) and all(map(close, actual, target))
        if isinstance(target, dict):
            return isinstance(actual, dict) and actual.keys() == target.keys() and all(
                close(actual[k], v) if k not in ("variance", "k") else matches(actual[k], v)
                for k, v in target.items())
        value = Decimal(target)
        exact = value.as_tuple().exponent >= -28 and len(value.as_tuple().digits) <= 28
        return matches(actual, target, Decimal(0) if exact else max(Decimal("5e-29"), abs(value) * Decimal("1e-28")))

    return close(result["outputs"], expected["outputs"]) and matches_matrix(result["covariance"], expected["covariance"])


def matches_matrix(actual, expected):
    return isinstance(actual, list) and len(actual) == len(expected) and all(
        isinstance(row, list) and len(row) == len(target) and all(map(matches, row, target))
        for row, target in zip(actual, expected))


def gum(run, check, xsd, extended, export):
    cases = {}
    for key, request, expected in chain(gum_vectors(extended), budget_vectors(extended)):
        if key in cases:
            raise ValueError(f"Duplicate GUM vector {key}")
        cases[key] = (request, expected)
    browser = {}

    def verify(path, key, result, request, reader):
        expected = cases[key][1]
        check(path, gum_matches(result, expected), (expected, result))
        if export and reader == "DCC.TS":
            browser[path] = dict(input=request, expected=result)

    for writer, reader in (("DCC.NET", "DCC.TS"), ("DCC.TS", "DCC.NET")):
        requests = {k: json.dumps(row[0]) for k, row in cases.items()}
        for key, result in run(writer, requests, "--gum").items():
            verify(f"gum/{writer}/{key}", key, result, requests[key], writer)

        outgoing = {f"{fmt}/{key}": json.dumps(dict(request, format=fmt))
                    for key, (request, expected) in cases.items() if "covariance" in request and "rejected" not in expected
                    for fmt in ("structured", "compact")}
        incoming = {}
        for name, result in run(writer, outgoing, "--gum").items():
            fmt, key = name.split("/")
            path = f"gum/{writer}/export/{name}"
            xml = result.get("xml")
            if not xml:
                check(path, False, result)
                continue
            matrix = ET.fromstring(xml.encode())
            tag = SI + ("covarianceMatrixXMLList" if fmt == "compact" else "covarianceMatrix")
            request = cases[key][0]
            root = matrix
            if fmt == "compact":
                # The XML-list type is local to the multivariate uncertainty region in D-SI.
                root = ET.Element(SI + "realListXMLList")
                ET.SubElement(root, SI + "valueXMLList").text = " ".join(["0"] * len(request["covariance"]))
                ET.SubElement(root, SI + "unitXMLList").text = r"\one"
                mu = ET.SubElement(root, SI + "measurementUncertaintyMultivariateXMLList")
                region = ET.SubElement(mu, SI + "ellipsoidalRegionMUXMLList")
                region.append(matrix)
                ET.SubElement(region, SI + "coverageFactorXMLList").text = "2"
                ET.SubElement(region, SI + "coverageProbabilityXMLList").text = "0.95"
            verdict = xsd.validate_tree(root)
            check(path, matrix.tag == tag and verdict.is_valid, verdict.errors or matrix.tag)
            # Receiver only gets the serialized matrix and the model parameters.
            parameters = dict(xml=xml, format=fmt, jacobian=request["jacobian"], k=request["k"])
            if "budget" in request:
                check(path + "/budget", gum_matches({"budget": result.get("budget")}, cases[key][1]), result)
                parameters["budget"] = request["budget"]
            incoming[name] = json.dumps(parameters)

        for name, result in run(reader, incoming, "--gum").items():
            verify(f"gum/{writer}->{reader}/{name}", name.split("/")[1], result, incoming[name], reader)
            if export and writer == "DCC.TS":
                browser[f"gum/browser->DCC.NET/{name}"] = dict(input=outgoing[name], expected=result)
    if export:
        Path("results/gum.json").write_text(json.dumps(browser, indent=2), encoding="utf8")
    return len(cases)


def monte_carlo_matches(result, expected):
    if "rejected" in expected:
        return result == expected and result.get("rejected") is True
    if result.keys() != expected.keys():
        return False
    for field, value in expected.items():
        if field in ("interval", "trials", "converged", "batches"):
            if type(result[field]) is not type(value) or result[field] != value:
                return False
        else:
            # Only arithmetic involving rounded roots or non-terminating decimals can differ.
            number = Decimal(value)
            exact = len(number.as_tuple().digits) <= 28 and number.as_tuple().exponent >= -28
            tolerance = Decimal(0) if exact else max(Decimal("5e-29"), abs(number) * Decimal("1e-26"))
            if not matches(result[field], value, tolerance):
                return False
    return True


def monte_carlo(run, check, xsd, extended, export):
    requests, expected, samples, browser = {}, {}, {}, {}
    for key, request, invalid in mc_vectors(extended):
        if key in requests:
            raise ValueError(f"Duplicate Monte Carlo vector {key}")
        requests[key] = json.dumps(request)
        expected[key], values = (dict(rejected=True), []) if invalid else mc_reference(request)
        if values:
            samples[key] = values
    peers = ("DCC.NET", "DCC.TS", "DCC.RS")
    for writer in peers:
        incoming = {}
        for key, result in run(writer, requests, "--mc").items():
            path = f"mc/{writer}/{key}"
            if export and writer == "DCC.TS":
                browser[path] = dict(input=requests[key], expected=dict(result))
            xml = result.pop("xml", None)
            result_xml = result.pop("resultXml", None)
            check(path, monte_carlo_matches(result, expected[key]), (expected[key], result))
            if key not in samples:
                continue
            if not xml or not result_xml:
                check(path + "/export", False, result)
                continue
            root = ET.fromstring(xml.encode())
            verdict = xsd.validate_tree(root)
            values = list(map(Decimal, root.findtext(SI + "valueXMLList", "").split()))
            check(path + "/export", root.tag == SI + "realListXMLList" and verdict.is_valid
                  and root.findtext(SI + "unitXMLList") == r"\volt" and values == samples[key], verdict.errors or values[:3])
            reading = ET.fromstring(result_xml.encode())
            verdict = xsd.validate_tree(reading)
            check(path + "/interval", reading.tag == SI + "real" and verdict.is_valid
                  and reading.find(".//" + SI + "coverageIntervalMU") is not None, verdict.errors or reading.tag)
            incoming["interval/" + key] = json.dumps(dict(resultXml=result_xml))
            # No model or seed leaves the writer. Recompute the statistics from the received values.
            incoming[key] = json.dumps(dict(xml=xml, probability=result["probability"], interval=result["interval"]))
        for reader in peers:
            if writer == reader:
                continue
            for key, result in run(reader, incoming, "--mc").items():
                path = f"mc/{writer}->{reader}/{key}"
                original = key.removeprefix("interval/")
                target = expected[original]
                if original != key:
                    target = {k: v for k, v in target.items() if k not in ("trials", "interval")}
                check(path, monte_carlo_matches(result, target), (target, result))
                if export and reader == "DCC.TS":
                    browser[path] = dict(input=incoming[key], expected=result)
                if export and writer == "DCC.TS":
                    browser[f"mc/browser->{reader}/{key}"] = dict(input=requests[original], expected=result)
    if export:
        Path("results/wasm-mc.json").write_text(json.dumps(dict(expected=expected,
            samples={k: list(map(str, v)) for k, v in samples.items()})), encoding="utf8")
        Path("results/monte-carlo.json").write_text(json.dumps(browser, indent=2), encoding="utf8")
    return len(requests)
