"""JCGM 106 cases and independent scalar and process reference calculations."""
from decimal import Decimal as D, localcontext
from math import atan, erf, exp, fsum, hypot, pi, sqrt

INF = D("Infinity")
PI = D("3.1415926535897932384626433832795028841971693993751058209749445923078164062862089986")


def cdf(z):
    """Positive-term expansion of the normal integral, using Decimal.exp for its density."""
    if abs(z) >= 13:
        return D(int(z > 0))
    term = total = z
    j = 1
    while True:
        j += 2
        term *= z*z / j
        if total + term == total:
            return D(".5") + total * (-z*z/2).exp() / (2*PI).sqrt()
        total += term


def mass(bounds, mean, u):
    lo, hi = bounds
    if not u:
        return D(lo <= mean <= hi)
    return cdf((hi-mean)/u) - cdf((lo-mean)/u)


def limits(data):
    return D(data.get("lower", "-Infinity")), D(data.get("upper", "Infinity"))


def global_normal(t, a, mean, process, measurement, bias):
    """Condition on standardized measurements instead of true values and use composite Simpson quadrature."""
    pc = mass(t, mean, process)
    observed = mean + bias
    pa = mass(a, observed, (process**2 + measurement**2).sqrt())
    if not process:
        return pc, pa, (1-pc)*pa, pc*(1-pa)
    if a[0] == a[1]:
        # A continuous measurement hits a single accepted value with probability zero.
        return pc, D(0), D(0), pc
    if not measurement:
        lo, hi = max(t[0], a[0]-bias), min(t[1], a[1]-bias)
        joint = mass((lo, hi), mean, process) if lo <= hi else D(0)
        return pc, pa, pa-joint, pc-joint
    if t == a == (-INF, mean) and not bias:
        # Angular fraction of either error wedge in the isotropic standard normal plane.
        risk = D(str(atan(float(measurement/process))/(2*pi)))
        return pc, pa, risk, risk

    s = hypot(float(process), float(measurement))
    gain = float(process)**2 / s
    posterior = float(process)*float(measurement)/s
    tl, tu = (float(x-mean) for x in t)
    al, au = (float(x-observed)/s for x in a)
    cuts = set(range(-12, 13))
    cuts.update(x for x in (al, au) if -12 < x < 12)
    for edge in (tl, tu):
        for j in range(-12, 13):
            point = (edge + j*posterior) / gain
            if -12 < point < 12:
                cuts.add(point)

    def integrand(z):
        p = (erf((tu-gain*z)/(sqrt(2)*posterior)) - erf((tl-gain*z)/(sqrt(2)*posterior))) / 2
        return exp(-z*z/2) / sqrt(2*pi) * (1-p if accepted else p)

    consumer, producer = [], []
    points = sorted(cuts)
    for left, right in zip(points, points[1:]):
        accepted = al <= (left+right)/2 <= au
        n = 2048
        h = (right-left)/n
        area = h/3 * (integrand(left) + integrand(right) +
                      fsum((2 if i % 2 == 0 else 4) * integrand(left+i*h) for i in range(1, n)))
        (consumer if accepted else producer).append(area)
    return pc, pa, D(str(fsum(consumer))), D(str(fsum(producer)))


def rounded(x, places=28):
    return str(x.quantize(D(1).scaleb(-places)).normalize())


def reference(request):
    with localcontext() as ctx:
        ctx.prec = 78
        kind = request["kind"]
        if kind == "mpe":
            # 100 V reference, 1 % MPE, 100.90 V indication with U = 0.20 V and k = 2.
            pc = mass((-D(1), D(1)), D(".90"), D(".10"))
            accepted = not request["guarded"]
        else:
            t = limits(request["tolerance"])
            w = D(request.get("guard", "0"))
            a = limits(request["acceptance"]) if "acceptance" in request else (t[0]+w, t[1]-w)
            if kind == "global":
                values = global_normal(t, a, D(request["mean"]), D(request["process"]),
                                       D(request["measurement"]), D(request.get("bias", "0")))
                return dict(zip(("pc", "pa", "consumer", "producer"), (rounded(v, 18) for v in values)))
            if kind == "pairs":
                pairs = [(t[0] <= D(x) <= t[1], a[0] <= D(y) <= a[1]) for x, y in request["pairs"]]
                def fraction(c, b):
                    return rounded(D(sum((c is None or c == x) and (b is None or b == y) for x, y in pairs)) / len(pairs))
                return dict(pc=fraction(True, None), pa=fraction(None, True),
                            consumer=fraction(False, True), producer=fraction(True, False))

            if kind == "capability":
                return dict(cm=rounded((t[1]-t[0])/(4*D(request["u"]))))
            y = D(request["measured"])
            accepted = a[0] <= y <= a[1]
            if kind == "interval":
                low, high, p = D(request["minimum"]), D(request["maximum"]), D(request["p"])
                return dict(accepted=accepted, low=str(p if t[0] <= low <= high <= t[1] else 0),
                            high=str(1-p if high < t[0] or low > t[1] else 1))
            if kind == "uniform":
                lo, hi = D(request["minimum"]), D(request["maximum"])
                pc = max(D(0), min(t[1], hi)-max(t[0], lo))/(hi-lo) if lo < hi else mass(t, lo, D(0))
            elif kind == "samples":
                values = list(map(D, request["samples"]))
                pc = D(sum(t[0] <= x <= t[1] for x in values)) / len(values)
            else:
                u = D(request["u"]) / (D(request["k"]) if kind == "expanded" else 1)
                pc = mass(t, D(request.get("estimate", y)), u)
        return dict(pc=rounded(pc), outside=rounded(1-pc), accepted=accepted,
                    consumer=rounded(1-pc) if accepted else None, producer=None if accepted else rounded(pc))


def vectors(extended=False):
    interval = dict(lower="-1", upper="1")
    upper = dict(upper="0")
    base = dict(kind="normal", tolerance=interval, measured="0", u="1", unit=r"\volt")
    # Sections 7.3.3 and 7.4. Use unrounded standardized distances.
    for name, spec in [
        ("diode", dict(tolerance=dict(upper="-5.40"), measured="-5.47", u=".05")),
        ("vessel", dict(tolerance=dict(lower="490"), measured="509.7", u="8.6", unit=r"\kilo\pascal")),
        ("oil", dict(tolerance=dict(lower="12.5", upper="16.3"), measured="13.6", u="1.8",
                     unit=r"\milli\metre\tothe{2}\second\tothe{-1}")),
    ]:
        for kind in ("standard", "expanded"):
            request = base | spec | dict(kind=kind, capture=True)
            if kind == "expanded":
                request.update(u=str(2*D(spec["u"])), k="2")
            yield name + "-" + kind, request, False

    for key, args in [
        ("two-sided", {}), ("on-limit", dict(measured="1", u=".1")),
        ("upper", dict(tolerance=upper)), ("lower", dict(tolerance=dict(lower="0"))),
        ("guarded-accept", dict(guard=".2", measured=".8", u=".1")),
        ("guarded-reject", dict(guard=".2", measured=".8000000000000000000000000001", u=".1")),
        ("expanded-zone", dict(guard="-.2", measured="1.2", u=".1")),
        ("asymmetric", dict(acceptance=dict(lower="-.9", upper=".7"), measured=".75")),
        ("point-pass", dict(measured="-1", u="0")), ("point-fail", dict(measured="1.1", u="0")),
        ("prior", dict(tolerance=upper, measured=".1", estimate="-.05", u=".02")),
        ("singleton", dict(tolerance=upper, measured=".1", estimate="0", u="0")),
        ("large-offset", dict(tolerance=dict(lower="100000000000000000000.1"), measured="100000000000000000000", u=".05")),
        ("small-scale", dict(tolerance=upper, measured="1e-28", u="1e-28")),
        ("far-tail", dict(tolerance=upper, measured="11")),
        ("off-scale", dict(tolerance=upper, measured="-1e20", u="1e-28")),
        ("expanded-third", dict(kind="expanded", measured=".75", k="3", capture=True)),
        ("dsi-rejection", dict(kind="standard", measured="1.1", guard=".25", capture=True)),
        ("uniform", dict(kind="uniform", minimum="-3", maximum="1")),
        ("disjoint", dict(kind="uniform", minimum="2", maximum="3", measured="2.5")),
        ("uniform-point", dict(kind="uniform", minimum="1", maximum="1")),
        ("samples", dict(kind="samples", samples=["-2", "-1", "0", "1", "1", "5"], capture=True)),
        ("samples-guard", dict(kind="samples", samples=["0", "1", "2"], measured=".9", guard=".2", capture=True)),
        ("pairs", dict(kind="pairs", pairs=[["0", "0"], ["1", "2"], ["2", "0"], ["2", "2"], ["2", "3"]])),
        ("pairs-asymmetric", dict(kind="pairs", guard=".1", pairs=[["1", "1"], ["2", "0"], ["1", "-1"]])),
    ]:
        yield key, base | args, False
    coverage = dict(base, kind="interval", p=".95", u=".2", capture=True)
    for name, lo, hi, y in [("contained", "-1", "1", "0"), ("touch", "1", "2", "1.5"),
                            ("outside", "-3", "-1.01", "-2"), ("overlap", ".1", "1.1", ".6")]:
        yield "coverage-" + name, dict(coverage, minimum=lo, maximum=hi, measured=y), False
    yield "capability", dict(base, kind="capability", u=".1", guard=".4"), False
    yield "capability-third", dict(base, kind="capability", u="1.5"), False
    for guarded in (False, True):
        yield f"mpe-{int(guarded)}", dict(kind="mpe", live="(100.90 ±0.20) V, k=2", reference="100 V",
                                         guarded=guarded, k="2"), False

    process = dict(kind="global", tolerance=upper, mean="0", process="1", measurement="1")
    for key, args in [
        ("resistor", dict(tolerance=dict(lower="1499.8", upper="1500.2"), mean="1500",
                          process=".12", measurement=".04", guard=".02")),
        ("quadrants", {}), ("precise", dict(measurement="1e-10")),
        ("perfect", dict(tolerance=interval, measurement="0", guard=".25")),
        ("biased", dict(tolerance=interval, bias=".4", guard="-.3")),
        ("fixed-inside", dict(process="0")), ("fixed-outside", dict(mean="1", process="0")),
        ("deterministic", dict(process="0", measurement="0")),
    ]:
        yield "process-" + key, process | args, False
    if extended:
        for i in range(-12, 13):
            yield f"tail-{i}", dict(base, tolerance=upper, measured=str(i)), False
        for i, width in enumerate(["-.4", "0", ".2", ".4", ".8", "1"]):
            yield f"guard-{i}", dict(process, tolerance=interval, guard=width, measurement=".2", bias="-.1"), False
        yield "process-narrow", dict(process, tolerance=interval, measurement="1e-6", bias=".0000001"), False
        yield "process-one-sided", dict(process, tolerance=dict(lower="-1"), mean="1", guard=".5"), False
    for key, args in [
        ("capability-one-side", dict(kind="capability", tolerance=upper)),
        ("capability-zero", dict(kind="capability", u="0")),
        ("interval-reversed", dict(kind="interval", minimum="1", maximum="0", p=".95")),
        ("interval-zero", dict(kind="interval", minimum="0", maximum="1", p="0")),
        ("no-limit", dict(tolerance={})), ("reversed", dict(tolerance=dict(lower="2", upper="1"))),
        ("guard-too-wide", dict(guard="1.1")), ("missing-side", dict(acceptance=upper)),
        ("negative", dict(u="-1")), ("invalid-support", dict(kind="uniform", minimum="1", maximum="0")),
        ("no-samples", dict(kind="samples", samples=[])), ("no-pairs", dict(kind="pairs", pairs=[])),
        ("wrong-unit", dict(kind="standard", limitUnit=r"\milli\volt")),
        ("wrong-pdf", dict(kind="expanded", k="2", distribution="rectangular")),
        ("negative-process", process | dict(process="-1")), ("negative-measurement", process | dict(measurement="-1")),
    ]:
        yield "invalid-" + key, base | args, True
