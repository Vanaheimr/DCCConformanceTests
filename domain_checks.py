"""Focused PTB rule checks and exact numeric reference cases."""
from copy import deepcopy
from decimal import Decimal
from pathlib import Path

from lxml import etree as ET

from vectors import DCC, READINGS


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


def calibration(run, check):
    # Reference / indicated / expanded uncertainty in volts:
    # (100, 100.10, .02), (300, 300.30, .06), (500, 500.10, .08).
    rows = {
        "low": ("100.10 V", ("100", "-0.10", ".02")),
        "midpoint": ("200.20 V", ("200", "-0.20", ".04")),
        "knot": ("300.30 V", ("300", "-0.30", ".06")),
        "scaled": ("0.40020 kV", (".4", "-.00020", ".00007")),
        "high": ("500.10 V", ("500", "-0.10", ".08")),
        "quadrature": ("(200.20 ±0.03) V, k=2, p=0.95, dist=normal", ("200", "-0.20", ".05")),
        "below": ("100.09 V", "System.ArgumentOutOfRangeException"),
        "above": ("500.11 V", "System.ArgumentOutOfRangeException"),
        "wrong-dimension": ("200 A", "System.ArgumentException"),
    }
    inputs = {k: v[0] for k, v in rows.items()}
    for key, result in run("DCC.NET", inputs, "--curve").items():
        expected = rows[key][1]
        if isinstance(expected, str):
            valid = result.get("error", "").startswith(expected + ":")
        else:
            fields = ("corrected", "correction", "uncertainty")
            valid = all(f in result and Decimal(result[f]) == Decimal(v) for f, v in zip(fields, expected))
        check(f"calibration/DCC.NET/{key}", valid, result)
