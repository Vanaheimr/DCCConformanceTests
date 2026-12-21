"""Independent ILAC-G8 decisions on complete DCC 3.4.0-rc.4 certificates."""
from copy import deepcopy
from decimal import Decimal as D, localcontext

from lxml import etree as ET

from vectors import SI
from vectors.schematron import add, find, scalar, si

BOTH = dict(lower="-1", upper="1")
UPPER = dict(upper="1")
LOWER = dict(lower="-1")


def certificate(values, uncertainties=None):
    doc = scalar()
    template = find(doc, "quantity")
    parent = template.getparent()
    parent.remove(template)
    for i, x in enumerate(values):
        q = deepcopy(template)
        q.set("id", f"q{i}")
        real = q.find(SI + "real")
        real.find(SI + "value").text = x
        if uncertainties:
            mu = si(si(real, "measurementUncertaintyUnivariate"), "expandedMU")
            si(mu, "valueExpandedMU", uncertainties[i])
            si(mu, "coverageFactor", "2")
            si(mu, "coverageProbability", "0.95")
        parent.append(q)
    return doc


def describe(rule):
    def number(x):
        return format(x.normalize(), "f") if x else "0"

    def interval(lo, hi):
        return f"[{number(lo) if lo.is_finite() else '*'},{number(hi) if hi.is_finite() else '*'}]"

    t = rule["tolerance"]
    lo, hi = D(t.get("lower", "-Infinity")), D(t.get("upper", "Infinity"))
    a = rule.get("acceptance", {})
    w = D(rule.get("guard", "0"))
    left, right = D(a.get("lower", lo + w)), D(a.get("upper", hi - w))
    prefix = f"DCC-Decision/1 {rule['mode']} TL={interval(lo, hi)}"
    guard = f"w={number(D(rule['multiplier']))}*U" if "multiplier" in rule else f"AL={interval(left, right)}"
    return f"{prefix} {guard} unit={rule['unit']}"


def decide(rule, x, u):
    """Classify signed distances to each tolerance edge, nearest guarded side wins."""
    mode = rule["mode"]
    acceptance = rule.get("acceptance")
    conditional = False
    for side, sign in (("lower", 1), ("upper", -1)):
        if side not in rule["tolerance"]:
            continue
        t = D(rule["tolerance"][side])
        distance = sign * (D(x) - t)
        width = D(rule.get("guard", "0"))
        if acceptance:
            width = sign * (D(acceptance[side]) - t)
        if "multiplier" in rule:
            width = D(rule["multiplier"]) * D(u)
        if mode != "nonBinary":
            if distance < width:
                return "noPass" if mode == "passOnly" else "fail"
        elif distance < 0:
            return "conditionalFail" if distance >= -width else "fail"
        elif width > 0 and distance <= width:
            conditional = True
    if conditional:
        return "conditionalPass"
    return "noFail" if mode == "failOnly" else "pass"


def case(name, values, uncertainties=None, *, invalid=False, mutation=None, **options):
    rule = dict(tolerance=BOTH, mode="nonBinary", unit=r"\volt") | options
    doc = certificate(values, uncertainties)
    if invalid:
        if name == "missing-id":
            del find(doc, "quantity").attrib["id"]
        expected = dict(rejected=True)
    else:
        with localcontext() as ctx:
            ctx.prec = 100
            statuses = [decide(rule, x, uncertainties[i] if uncertainties else None) for i, x in enumerate(values)]
            convention = describe(rule)
        if mutation:
            statement = add(add(find(doc, "administrativeData"), "statements"), "statement")
            ids = [f"q{i}" for i in range(len(values))]
            if mutation == "unknown":
                ids[0] = "missing"
            if mutation == "references":
                ids.reverse()
            if mutation == "convention":
                convention += " changed"
            if mutation == "status":
                statuses[0] = "fail"
            if mutation == "order":
                statuses.reverse()
            if mutation == "count":
                statuses.pop()
            if mutation == "uncertainty":
                doc.find(".//" + SI + "valueExpandedMU").text = ".1"
            if mutation == "reading":
                doc.find(".//" + SI + "value").text = "0"
            statement.set("refId", " ".join(ids))
            add(statement, "convention", convention)
            tag = "conformity" if len(values) == 1 and mutation != "shape" else "conformityXMLList"
            add(statement, tag, ("  " if mutation == "spacing" else " ").join(statuses))
        if mutation == "unknown":
            expected = dict(rejected=True, errors=["REF-UNKNOWN"])
        else:
            expected = dict(statuses=statuses, convention=convention, consistent=mutation in (None, "spacing"),
                            valid=True, errors=["SPACE-STATUS"] if mutation == "spacing" else [])
    request = dict(rule, xml=ET.tostring(doc, encoding="unicode"), capture=not mutation)
    return name, request, expected


def vectors(extended=False):
    for mode in ("binary", "nonBinary", "passOnly", "failOnly"):
        yield case(mode, [".799", ".80", ".81", "1.0", "1.1", "1.20", "1.201"], guard=".20", mode=mode)
    for name, value in [("inside", "0"), ("inner", ".8"), ("limit", "1"),
                        ("outer", "1.2"), ("beyond", "1.2000000000000000000000000001")]:
        yield case(name, [value], tolerance=UPPER, guard=".2")
    yield case("simple", ["-1", "1", "1.01"], mode="binary")
    yield case("zero", ["-1.1", "-1", "1", "1.1"], guard="0")
    yield case("lower", ["-1.21", "-1.2", "-1.1", "-1", "-.8", "-.79"], tolerance=LOWER, guard=".2")
    yield case("asymmetric", ["-1.2", "-1.1", "-.95", "-.9", "0", ".7", "1.3", "1.31"],
               acceptance=dict(lower="-.9", upper=".7"))
    yield case("guarded-rejection", ["-1.2", "1.20", "1.21"], guard="-.20", mode="binary")
    yield case("expanded", [".85", ".85", "1.15", "1.15"], [".2", ".4", ".2", ".4"], multiplier=".5")
    yield case("expanded-binary", [".8", ".81"], [".2", ".2"], multiplier="1", mode="binary")
    yield case("expanded-negative", ["1.2", "1.201"], [".2", ".2"], multiplier="-1", mode="binary")
    for mutation in ("convention", "references", "order", "count", "uncertainty", "reading", "status", "shape", "unknown", "spacing"):
        count = 1 if mutation in ("shape", "status") else 3
        yield case("changed-" + mutation, [".85", ".2", "1.1"][:count], [".2"] * count,
                   multiplier="1", mutation=mutation)
    for name, args in [
        ("missing-id", {}), ("missing-U", dict(multiplier="1")), ("unit", dict(unit=r"\ampere")),
        ("outward", dict(guard="-.1")), ("negative-r", dict(multiplier="-1")),
        ("double-guard", dict(multiplier="1", guard=".2")), ("empty-acceptance", dict(guard="1.1")),
        ("unknown-mode", dict(mode="invalid")),
    ]:
        yield case(name, ["0"], None if name == "missing-U" else [".2"], invalid=True, **args)
    if extended:
        for i, width in enumerate(("0.0000000000000000000000000001", ".125", ".5", "1")):
            with localcontext() as ctx:
                ctx.prec = 80
                xs = [format(sign * (D(1) + D(width)*D(k)/2), "f")
                      for sign in (-1, 1) for k in (-2, -1, 0, 1, 2)] if i else [
                          "-1.0000000000000000000000000001", "-1", "-.9999999999999999999999999999",
                          ".9999999999999999999999999999", "1", "1.0000000000000000000000000001"]
            for mode in ("binary", "nonBinary", "passOnly", "failOnly"):
                yield case(f"boundary-{mode}-{i}", xs, [width] * len(xs), multiplier="1", mode=mode)
        yield case("zero-upper", ["-1.01", "-1", ".99", "1", "1.01"], acceptance=dict(lower="-.8", upper="1"))
        yield case("dynamic-empty", [".1"], ["2"], invalid=True, multiplier="1")
