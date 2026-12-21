"""JCGM 101 reference calculations with independent decimal logarithms and centered residuals."""
from decimal import Decimal as D, ROUND_HALF_UP, localcontext


def words(seed):
    """SplitMix64 stream, shared solely for reproducible simulation."""
    mask = (1 << 64) - 1
    while True:
        seed = (seed + 0x9E3779B97F4A7C15) & mask
        x = seed
        for shift, constant in [(30, 0xBF58476D1CE4E5B9), (27, 0x94D049BB133111EB)]:
            x = ((x ^ (x >> shift)) * constant) & mask
        yield x ^ (x >> 31)


def draws(request):
    stream = words(int(request["seed"]))

    def uniform():
        return D(((2 * next(stream) + 1) * 10**24) // 2**65).scaleb(-24)

    def normals():
        while True:
            x, y = ((D(next(stream)) + D(".5")) / (1 << 63) - 1 for _ in range(2))
            r = x*x + y*y
            if r < 1:
                multiplier = (-2 * r.ln() / r).sqrt()
                for z in (x, y):
                    yield (z * multiplier).quantize(D("1e-24"))

    z = normals()
    i = 0
    while True:
        match request["model"]:
            case "shift":
                offset = D(request["shift"]) if i >= 10000 else D(0)
                yield (1 if i % 2 else -1) + offset
                i += 1
            case "constant":
                yield D("17.125")
            case "rectangular":
                yield uniform() * 2 - 1
            case "triangular":
                yield uniform() + uniform() - 1
            case "normal":
                yield next(z)
            case "square":
                yield (uniform() * 2 - 1) ** 2
            case "joint":
                # Analytic two-input Gaussian transform for voltage and current.
                a, b = next(z), next(z)
                yield (12 + D(".1") * a) * (2 - D(".005") * a + D(".000375").sqrt() * b)
            case "difference":
                if len(request["means"]) == 2:
                    yield D(2)
                else:
                    # Three-dimensional case with a zero middle pivot.
                    a, _, c = next(z), next(z), next(z)
                    yield -a - c
            case _:
                raise ValueError(request["model"])


def summary(values, probability, interval):
    n = len(values)
    q = int((n * D(probability)).to_integral_value(rounding=ROUND_HALF_UP))
    if not 0 < q < n:
        raise ValueError("Unrepresentable interval")
    ordered = sorted(values)
    rank = (n - q + 1) // 2 - 1
    if interval == "shortest":
        rank = min(range(n - q), key=lambda i: ordered[i + q] - ordered[i])
    mean = sum(values) / n
    u = (sum((x - mean)**2 for x in values) / (n - 1)).sqrt()
    return dict(trials=n, interval=interval, probability=probability, mean=str(mean), u=str(u),
                lower=str(ordered[rank]), upper=str(ordered[rank + q]))


def reference(request, *, validation=False):
    """Evaluate scalar fixtures and the four adaptive stopping statistics independently."""
    with localcontext() as ctx:
        ctx.prec = 78
        probability = request["probability"]
        interval = request["interval"]
        if "samples" in request:
            return summary(list(map(D, request["samples"])), probability, interval), []
        stream = draws(request)
        if "maxBatches" not in request:
            values = [next(stream) for _ in range(request["trials"])]
            return summary(values, probability, interval), values if request.get("capture") else []

        batches, values = [], []
        size = max(10000, int((100 / (1 - D(probability))).to_integral_value(rounding="ROUND_CEILING")))
        for h in range(1, request["maxBatches"] + 1):
            batch = [next(stream) for _ in range(size)]
            batches.append(summary(batch, probability, interval))
            values.extend(batch)
            if h == 1:
                continue
            pooled = summary(values, probability, interval)
            u = D(pooled["u"])
            digits = request.get("digits", 2)
            rounded = u.quantize(D(1).scaleb(u.adjusted() - digits + 1))
            delta = D(".5").scaleb(rounded.adjusted() - digits + 1) if u else D(0)

            if validation:
                delta /= 5  # JCGM 101 section 8.2

            def stable(field):
                stats = [D(row[field]) for row in batches]
                mean = sum(stats) / h
                return 2 * (sum((x - mean)**2 for x in stats) / (h * (h - 1))).sqrt() <= delta

            converged = all(stable(field) for field in ("mean", "u", "lower", "upper"))
            if converged or h == request["maxBatches"]:
                return dict(pooled, converged=converged, batches=h, tolerance=str(delta)), []
        raise ValueError("Need at least two batches")


def vectors(extended=False):
    """Yield ID, request and expected rejection. Nightly increases the sample sizes."""
    default = dict(seed="0", trials=128, probability="0.95", interval="symmetric", model="normal")
    power = dict(model="joint", means=["12", "2"], covariance=[[".01", "-.0005"], ["-.0005", ".0004"]])
    for key, args in [
        ("ordered", dict(samples=list("9102837465"), probability=".6")),
        ("half-up", dict(samples=list("10234"), probability=".5")),
        ("shortest", dict(samples=["20", "1", "0", "5", "6", "8", "4", "7", "9", "3"],
                          probability=".6", interval="shortest")),
        ("ties", dict(samples=list("0123456789"), probability=".6", interval="shortest")),
        ("large-offset", dict(samples=[str(10**20 + x) for x in (-1, 0, 1)], probability=".5")),
        ("tiny", dict(samples=["-1e-28", "0", "1e-28"], probability=".5")),
        ("singular", dict(model="difference", means=["5", "3"], covariance=[["1", "1"], ["1", "1"]])),
        ("zero-pivot", dict(model="difference", means=["0"]*3,
                            covariance=[["1", "0", "2"], ["0", "0", "0"], ["2", "0", "5"]])),
        ("adaptive-constant", dict(model="constant", maxBatches=3)),
        ("adaptive-budget", dict(model="rectangular", maxBatches=2)),
        ("adaptive-one-digit", dict(model="rectangular", maxBatches=5, digits=1)),
    ]:
        yield key, default | args, False
    for model in ("rectangular", "normal", "triangular"):
        yield "wire-" + model, dict(default, model=model, capture=True, seed=str(2**64 - 1)), False
    for n in ([4096, 32768] if extended else [4096]):
        for key, args in [("uniform", dict(model="rectangular")), ("triangle", dict(model="triangular")),
                          ("gaussian", dict(model="normal")), ("power", power), ("square", dict(model="square")),
                          ("square-shortest", dict(model="square", interval="shortest"))]:
            yield f"{key}-{n}", default | dict(seed="20261221", trials=n) | args, False
    if extended:
        yield "adaptive-tail", dict(default, model="rectangular", maxBatches=2, probability=".995"), False
    for key, args in [
        ("zero-trials", dict(trials=0)), ("too-few", dict(trials=8)), ("zero-gap", dict(probability=".001")),
        ("invalid-p", dict(probability="1")), ("negative-p", dict(probability="-.5")),
        ("invalid-interval", dict(interval="other")), ("one-sample", dict(samples=["1"])),
        ("negative-u", dict(model="negative")), ("reversed", dict(model="reversed")),
        ("indefinite", power | dict(covariance=[["1", "2"], ["2", "1"]])),
        ("dimension", power | dict(means=["0"])), ("budget", dict(maxBatches=1)),
        ("precision", dict(maxBatches=2, digits=0)),
    ]:
        yield key, default | args, True
