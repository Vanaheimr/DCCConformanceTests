"""Independent joint conformity reference and DCC statement fixtures."""
from decimal import Decimal as D, localcontext
from fractions import Fraction as F

from lxml import etree as ET

from vectors import DCC, SI
from vectors.decisions import BOTH, certificate, describe
from vectors.monte_carlo import draws
from vectors.schematron import add, find


def box(n=2):
    return dict(box=[BOTH] * n)


def ellipse(matrix, center=None, radius="1"):
    return dict(shape=matrix, center=center or ["0"] * len(matrix), radius=radius)


IDENTITY = [["1", "0"], ["0", "1"]]
DISK = ellipse(IDENTITY)
LINE = ellipse([["1", "-1"], ["-1", "1"]])
TILTED = ellipse([["1", ".8"], [".8", "1"]])
QUADRANT = dict(box=[dict(upper="0")] * 2)
ZERO = ["0", "0"]


def number(x):
    return format(D(x).normalize(), "f") if D(x) else "0"


def description(region):
    def row(v):
        return "[" + ",".join(map(number, v)) + "]"

    if "box" in region:
        return "box(" + ",".join("[" + ",".join(number(a[s]) if s in a else "*" for s in ("lower", "upper"))
                                 + "]" for a in region["box"]) + ")"
    matrix = "[" + ",".join(map(row, region["shape"])) + "]"
    return f"ellipsoid({row(region['center'])},{matrix},{number(region['radius'])})"


def inside(region, values):
    if "box" in region:
        return all(D(a.get("lower", "-Infinity")) <= D(x) <= D(a.get("upper", "Infinity"))
                   for a, x in zip(region["box"], values, strict=True))
    # Solve S z = x - center by exact Gauss-Jordan reduction. A free coordinate
    # can be set to zero because the residual is orthogonal to the null space.
    delta = [F(x) - F(c) for x, c in zip(values, region["center"], strict=True)]
    rows = [list(map(F, row)) + [d] for row, d in zip(region["shape"], delta, strict=True)]
    pivots = []
    for col in range(len(delta)):
        i = len(pivots)
        p = next((r for r in range(i, len(rows)) if rows[r][col]), None)
        if p is None:
            continue
        rows[i], rows[p] = rows[p], rows[i]
        rows[i] = [x / rows[i][col] for x in rows[i]]
        for k, row in enumerate(rows):
            if k != i and row[col]:
                rows[k] = [x - row[col] * y for x, y in zip(row, rows[i])]
        pivots.append(col)
    if any(row[-1] for row in rows[len(pivots):]):
        return False
    return sum(delta[col] * rows[i][-1] for i, col in enumerate(pivots)) <= F(region["radius"])**2


def normal(stream, means, covariance, scales=None):
    """Decimal Cholesky with one standard variate per axis, including redundant axes."""
    n = len(means)
    lower = [[D(0)] * n for _ in range(n)]
    for i in range(n):
        for j in range(i + 1):
            v = D(covariance[i][j]) - sum(lower[i][k] * lower[j][k] for k in range(j))
            if i == j:
                lower[i][i] = v.sqrt()
            elif lower[j][j]:
                lower[i][j] = v / lower[j][j]
    while True:
        z = [next(stream) for _ in means]
        yield [D(m) + (D(scales[i]) if scales else 1) * sum(v * x for v, x in zip(row, z))
               for i, (m, row) in enumerate(zip(means, lower))]


def probability(count, total):
    return number((D(count) / total).quantize(D("1e-28")))


def reference(j):
    with localcontext() as ctx:
        ctx.prec = 90
        kind = j["kind"]
        t = j["tolerance"]
        a = j.get("acceptance", t)
        n = j["trials"]
        stream = draws(dict(model="normal", seed=j["seed"]))
        if kind in ("pairs", "process"):
            if kind == "pairs":
                pairs = j["pairs"]
            else:
                x = normal(stream, j["means"], j["covariance"])
                e = normal(stream, j.get("bias", ["0"] * len(j["means"])), j["errors"])
                pairs = []
                for _ in range(n):
                    row = next(x)
                    pairs.append((row, [v + b for v, b in zip(row, next(e))]))
            outcomes = [(inside(t, x), inside(a, y)) for x, y in pairs]
            pc, pa = map(sum, zip(*outcomes))
            return {k: probability(count, len(pairs)) for k, count in
                    dict(pc=pc, pa=pa, consumer=outcomes.count((False, True)), producer=outcomes.count((True, False))).items()}

        if kind == "samples":
            rows = j["samples"]
            n = len(rows)
        else:
            sample = normal(stream, j["means"], j.get("correlations", j.get("covariance")), j.get("u"))
            rows = (next(sample) for _ in range(n))
        hits = sum(inside(t, x) for x in rows)
        accepted = inside(a, j["measured"])
        pc = probability(hits, n)
        return dict(accepted=accepted, trials=n, hits=hits, pc=pc, meets=hits >= n * D(j["minimum"]),
                    consumer=number(1 - D(pc)) if accepted else None, producer=None if accepted else pc)


def measurement(name, values, region, *, acceptance=None, mutation=None):
    n = len(values)
    units = [r"\volt", r"\ampere", r"\watt"][:n]
    j = dict(kind="dcc", units=units, tolerance=region, individual=[BOTH] * n)
    if acceptance:
        j["acceptance"] = acceptance
    doc = certificate(values)
    for real, unit in zip(doc.iter(SI + "real"), units, strict=True):
        real.find(SI + "unit").text = unit
    status = "pass" if inside(acceptance or region, values) else "fail"
    axes = ["pass" if abs(D(v)) <= 1 else "fail" for v in values]
    text = f"DCC-Joint/1 T={description(region)} A={description(acceptance or region)} units=[{','.join(units)}]"
    if mutation:
        statements = add(find(doc, "administrativeData"), "statements")
        joint = add(statements, "statement")
        ids = [f"q{i}" for i in range(n)]
        joint.set("refId", " ".join(reversed(ids) if mutation == "order" else ids))
        if mutation == "rule":
            text = text.replace("DCC-Joint/1", "DCC-Joint/2")
        if mutation == "aggregate":
            status = "pass" if status == "fail" else "fail"
        if mutation == "individual":
            axes[0] = "fail"
        if mutation == "value":
            doc.find(".//" + SI + "value").text = "0"
        add(joint, "convention", text)
        add(joint, "conformity", status)
        for key, unit, axis in zip(ids, units, axes):
            statement = add(statements, "statement")
            statement.set("refId", ids[-1] if mutation == "axis-reference" and key == ids[0] else key)
            limits = dict(upper="1") if mutation == "axis-rule" and key == ids[0] else BOTH
            add(statement, "convention", describe(dict(unit=unit, mode="binary", tolerance=limits)))
            add(statement, "conformity", axis)
    expected = dict(statuses=[status], individual=axes, convention=text, consistent=not mutation, valid=True, errors=[])
    return "joint-" + name, dict(joint=j, capture=not mutation, xml=ET.tostring(doc, encoding="unicode")), expected


def vectors(extended=False):
    default = dict(kind="samples", measured=[".8", ".8"], units=[r"\one"] * 2, tolerance=box(), minimum=".5",
                   trials=512, seed="903", products=[[r"\one"] * 2] * 2)
    samples = [["1", "1"], ["1", "-1"], ["-1", "-1"], ["0", "0"], ["2", "0"], [".6", ".8"]]

    def case(name, invalid=False, **args):
        j = default | args
        return "joint-" + name, dict(joint=j), dict(rejected=True) if invalid else reference(j)

    yield case("box", samples=samples)
    yield case("disk", tolerance=DISK, samples=samples)
    yield case("inner-disk", acceptance=DISK, samples=samples)
    yield case("tilted", tolerance=TILTED, acceptance=box(), samples=samples)
    yield case("line", tolerance=LINE, samples=samples)
    yield case("point", tolerance=ellipse([["0", "0"], ["0", "0"]]), samples=samples)
    yield case("threshold", samples=[ZERO, ZERO, ["2", "2"]], minimum=".6666666666666666666666666667")
    yield case("paired", samples=[ZERO, ["2", "2"]])
    yield case("permuted", samples=[["2", "0"], ["0", "2"]])
    yield case("risks", kind="pairs", acceptance=DISK, pairs=[[ZERO, ZERO], [["2", "0"], ZERO],
               [["1", "1"], ["1", "1"]], [["2", "0"], ["2", "0"]], [ZERO, ["3", "0"]]])
    yield case("bias", kind="process", covariance=IDENTITY, errors=[[".04", ".01"], [".01", ".09"]],
               means=ZERO, bias=[".1", "-.2"], acceptance=DISK)
    for i, rho in enumerate(("0", "1", "-1", ".8", "-.8", ".9999999999999999999999999999")):
        matrix = [["1", rho], [rho, "1"]]
        for kind in ("normal", "correlated"):
            args = dict(covariance=matrix) if kind == "normal" else dict(correlations=matrix, u=["1", "1"])
            yield case(f"{kind}-{i}", kind=kind, tolerance=QUADRANT, measured=ZERO, means=ZERO, **args)
    yield case("offset-correlation", kind="correlated", tolerance=DISK, means=[".2", "-.4"],
               u=[".1", "2"], correlations=TILTED["shape"])
    yield case("zero-scale", kind="correlated", tolerance=LINE, means=ZERO,
               u=["0", "0"], correlations=IDENTITY)
    yield case("units", kind="normal", tolerance=DISK, means=[".2", ".1"], units=[r"\volt", r"\ampere"],
               products=[[r"\volt\tothe{2}", r"\volt\ampere"], [r"\ampere\volt", r"\ampere\tothe{2}"]],
               covariance=[[".25", "-.1"], ["-.1", ".16"]])
    for key, args in [
        ("empty", dict(samples=[])), ("dimension", dict(samples=[["1"]])), ("short-measurement", dict(measured=["0"])),
        ("single", dict(tolerance=box(1))), ("mixed", dict(acceptance=box(3))),
        ("unbounded", dict(tolerance=dict(box=[{}, BOTH]))), ("bad-threshold", dict(minimum="1.1")),
        ("negative-radius", dict(tolerance=ellipse(IDENTITY, radius="-1"))),
        ("shape", dict(tolerance=ellipse([["1", "0"], ["1", "1"]]))),
        ("indefinite", dict(tolerance=ellipse([["1", "2"], ["2", "1"]]))),
        ("bad-pair", dict(kind="pairs", pairs=[[ZERO]])), ("empty-pairs", dict(kind="pairs", pairs=[])),
        ("bad-unit", dict(kind="normal", means=ZERO, covariance=IDENTITY, units=[r"\volt", r"\ampere"])),
        ("bad-correlation", dict(kind="correlated", means=ZERO, correlations=[["1", "2"], ["2", "1"]], u=ZERO)),
        ("negative-u", dict(kind="correlated", means=ZERO, correlations=IDENTITY, u=["-1", "1"])),
        ("bad-trials", dict(kind="normal", means=ZERO, covariance=IDENTITY, trials=0)),
    ]:
        yield case("invalid-" + key, True, **(dict(samples=samples) | args))

    yield measurement("inside", [".6", ".8"], DISK)
    yield measurement("corner", [".8", ".8"], box(), acceptance=DISK)
    yield measurement("outside", ["1.1", "0"], DISK)
    yield measurement("tilted-dcc", ["-.7", ".7"], TILTED)
    yield measurement("singular", [".7", "-.7"], LINE)
    yield measurement("three", [".6", "0", ".8"], ellipse([["1","0","0"], ["0","0","0"], ["0","0","1"]]))
    for mutation in ("order", "rule", "individual", "aggregate", "value", "axis-rule", "axis-reference"):
        yield measurement("changed-" + mutation, [".8", ".8"], DISK, mutation=mutation)
    if extended:
        yield case("large-sample", kind="normal", tolerance=DISK, covariance=IDENTITY, means=ZERO, trials=8192)
        yield case("large-process", kind="process", covariance=TILTED["shape"], means=ZERO,
                   errors=[[".01", "-.01"], ["-.01", ".01"]], trials=4096)
        for n in (3, 5, 8):
            shape = [["1" if i == j else ".25" for i in range(n)] for j in range(n)]
            yield case(f"multi-{n}", kind="correlated", tolerance=ellipse(shape, radius="2"),
                       measured=["0"]*n, means=["0"]*n, u=["1"]*n, units=[r"\one"]*n, correlations=shape, trials=256)
        for i, width in enumerate((".1", "2", "0.00000000000001")):
            region = ellipse(IDENTITY, ["1", "-1"], width)
            p = D(width)
            with localcontext() as ctx:
                ctx.prec = 60
                edge = format(1 + p, "f")
                beyond = format(1 + p + D("1e-28"), "f")
            yield case(f"translated-{i}", tolerance=region, measured=[edge, "-1"], samples=[[edge, "-1"], [beyond, "-1"]])
            yield measurement(f"translated-dcc-{i}", [beyond, "-1"], region)
