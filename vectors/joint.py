"""Independent joint Monte Carlo oracle using integer Gram-Schmidt projections."""
from decimal import Decimal as D, localcontext
from math import gcd, lcm

from vectors.monte_carlo import words


def stochastic(request):
    stream = words(int(request["seed"]))

    def uniform():
        return D(((2 * next(stream) + 1) * 10**24) // 2**65).scaleb(-24)

    for _ in range(request["trials"]):
        if request["model"] == "nonlinear":
            x, y = 2 * uniform() - 1, 2 * uniform() - 1
            yield [x - y, x * y, x * x]
        else:
            while True:
                x, y = ((D(next(stream)) + D(".5")) / (1 << 63) - 1 for _ in range(2))
                radius = x*x + y*y
                if radius < 1:
                    break
            factor = (-2 * radius.ln() / radius).sqrt()
            shared = (2 * uniform() - 1) * D("2.3874672772626644")
            yield [(z * factor).quantize(D("1e-24")) * D(".316227766016837933") + shared for z in (x, y)]


def dot(a, b):
    return sum(x * y for x, y in zip(a, b, strict=True))


def projections(columns):
    """Orthogonalize in observation space. Remove dependent columns exactly."""
    basis = []
    for column in columns:
        v = column
        for direction in basis:
            norm, cross = dot(direction, direction), dot(direction, v)
            v = [norm * x - cross * y for x, y in zip(v, direction)]
            divisor = gcd(*v)
            if divisor > 1:
                v = [x // divisor for x in v]
        if any(v):
            basis.append(v)
    return basis


def grid(rows, bins, probability):
    minima, maxima = list(map(min, zip(*rows))), list(map(max, zip(*rows)))
    counts = {}
    for row in rows:
        key = tuple(0 if lo == hi else min(bins - 1, int((x - lo) * bins // (hi - lo)))
                    for x, lo, hi in zip(row, minima, maxima))
        counts[key] = counts.get(key, 0) + 1
    cells, covered = [], 0
    for indices in sorted(counts, key=counts.get, reverse=True):
        cells.append(dict(indices=list(indices), count=counts[indices]))
        covered += counts[indices]
        if covered >= probability * len(rows):
            break
    return dict(minimum=list(map(str, minima)), maximum=list(map(str, maxima)), cells=cells, covered=covered)


def reference(request):
    with localcontext() as ctx:
        ctx.prec = 100
        p = D(request["probability"])
        region = request["region"]
        if "maxBatches" in request:
            # Eleven balanced batches. Five can change correlation or tail
            # weight while keeping each mean and variance fixed.
            n = 110000
            r = D(4) / 11 if request["model"] == "drift" else D(0)
            radius = D(2) if request["model"] == "tails" else D(1)
            v = D(n) / (n - 1)
            return dict(estimates=["0", "0"], trials=n, covered=n, rank=2, region=region, probability=str(p),
                        covariance=[[str(v), str(v*r)], [str(v*r), str(v)]], u=[str(v.sqrt())]*2,
                        correlation=[["1", str(r)], [str(r), "1"]], k=str(radius/v.sqrt()), batches=11,
                        converged=request["model"] == "stable", rho=".05", kappa=".05", tolerances=[".05", ".05"])
        rows = ([list(map(D, row)) for row in request["samples"]] if "samples" in request
                else list(stochastic(request)))
        if "bins" in request:
            return grid(rows, request["bins"], p)
        n = len(rows)
        scale = 10 ** max(0, -min(x.as_tuple().exponent for row in rows for x in row))
        integer = [[int(x * scale) for x in col] for col in zip(*rows, strict=True)]
        sums = list(map(sum, integer))
        columns = [[n * x - total for x in col] for col, total in zip(integer, sums)]
        products = [[dot(x, y) for y in columns] for x in columns]
        norms = [dot(x, x) for x in columns]
        denominator = n*n*(n-1)*scale**2
        covariance = [[str(D(x) / denominator) for x in row] for row in products]
        correlation = [[str(D(x) / D(norms[i] * norms[j]).sqrt()) if norms[i] and norms[j] else None
                        for j, x in enumerate(row)] for i, row in enumerate(products)]
        basis = projections(columns)
        axes = basis if region == "ellipsoidal" else [x for x in columns if any(x)]
        lengths = [dot(axis, axis) for axis in axes]
        common = lcm(*lengths)
        scores = [0] * n
        for axis, length in zip(axes, lengths):
            for i, x in enumerate(axis):
                d = x * x * (common // length)
                scores[i] = scores[i] + d if region == "ellipsoidal" else max(scores[i], d)
        index = int((p * n).to_integral_value(rounding="ROUND_CEILING")) - 1
        limit = sorted(scores)[index]
        return dict(trials=n, probability=str(p), region=region, estimates=[str(D(x) / (n * scale)) for x in sums],
                    u=[str((D(x) / denominator).sqrt()) for x in norms], rank=len(basis),
                    covariance=covariance, correlation=correlation, k=str((D(limit * (n - 1)) / common).sqrt()),
                    covered=sum(x <= limit for x in scores))


def vectors(extended=False):
    base = dict(probability="0.95", region="ellipsoidal", seed="20261221")
    for name, rows, units in [
        ("nonlinear", [[i, i*i] for i in range(8)], [r"\volt", r"\milli\ampere"]),
        ("negative", [[1, 9], [2, 6], [3, 5], [4, 4], [6, 1]], [r"\metre", r"\second"]),
        ("three", [[i, i*i, i % 3] for i in range(-4, 5)], [r"\one", r"\volt", r"\ampere"]),
        ("singular", [[7, i, -2*i] for i in range(5)], None),
        ("constant", [[4, 5]]*3, None),
        ("ties", [[-1, -1], [1, -1], [-1, 1], [1, 1]], None),
        ("offset", [[10**20 + i, 10**20 - i*i] for i in range(6)], None),
        ("small", [["1e-14", "-1e-14"], ["0", "0"], ["-1e-14", "1e-14"]], None),
        ("rank-two", [[i, i, j, i+j] for i in range(-2, 3) for j in range(4)], None),
    ]:
        for region in ("ellipsoidal", "rectangular"):
            request = dict(base, samples=[list(map(str, row)) for row in rows], region=region)
            if name in ("ties", "rank-two"):
                request["probability"] = ".51"
            if units:
                request["units"] = units
            yield name + "-" + region, request, False
    for model in ("stable", "drift", "tails"):
        yield model, dict(base, model=model, maxBatches=11, region="rectangular"), False
    for bins in (2, 7):
        yield f"grid-{bins}", dict(base, bins=bins, probability=".7",
                                   samples=[[str(i), str(i**2), "3"] for i in range(-5, 6)]), False
    for n in ([1024, 10000] if extended else [1024]):
        for model in ("shared", "nonlinear"):
            for region in ("ellipsoidal", "rectangular"):
                request = dict(base, model=model, trials=n, region=region)
                if n == 1024:
                    request["units"] = [r"\volt"]*2 if model == "shared" else [r"\one"]*3
                yield f"{model}-{region}-{n}", request, False
    if extended:
        for d in (4, 6, 8):
            rows = [[str((x**j + 3*j) % 101) for j in range(1, d+1)] for x in range(50)]
            yield f"dimension-{d}", dict(base, samples=rows, probability=".865"), False
    default = dict(base, samples=[["0", "1"], ["1", "0"]])
    for key, args in [
        ("empty", dict(samples=[])), ("one", dict(samples=[["1", "2"]])),
        ("scalar", dict(samples=[["1"], ["2"]])), ("ragged", dict(samples=[["0", "1"], ["1", "2", "3"]])),
        ("zero-p", dict(probability="0")), ("one-p", dict(probability="1")),
        ("shape", dict(region="other")), ("one-bin", dict(bins=1)),
    ]:
        yield key, default | args, True
    yield "budget", dict(base, model="stable", maxBatches=10), True
    yield "trials", dict(base, model="shared", trials=1), True
