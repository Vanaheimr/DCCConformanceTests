"""Independent first-order GUM oracle. Exact pair sums, decimal roots only at the end."""
from decimal import Decimal, localcontext
from fractions import Fraction


def reference(request):
    """Expand diagonal and pair terms explicitly instead of multiplying matrices."""
    with localcontext() as ctx:
        ctx.prec = 180

        def number(x):
            return Decimal(x.numerator) / Decimal(x.denominator)

        if "covariance" in request:
            cov = [[Fraction(x) for x in row] for row in request["covariance"]]
        else:
            u = list(map(Fraction, request["uncertainties"]))
            cov = [[u[i] * u[j] * Fraction(x) for j, x in enumerate(row)]
                   for i, row in enumerate(request["correlations"])]
        rows = [list(map(Fraction, row)) for row in request["jacobian"]]

        def moment(a, b):
            diagonal = sum(a[i] * b[i] * cov[i][i] for i in range(len(cov)))
            pairs = sum((a[i] * b[j] + a[j] * b[i]) * cov[i][j]
                        for i in range(len(cov)) for j in range(i))
            return number(diagonal + pairs)

        matrix = [[str(moment(a, b)) for b in rows] for a in rows]
        outputs = []
        for i, row in enumerate(matrix):
            u = Decimal(row[i]).sqrt()
            expanded = str(u * Decimal(request["k"]))
            outputs.append(dict(variance=row[i], standard=str(u), expanded=expanded, k=request["k"],
                                jointStandard=str(u), jointExpanded=expanded))
        return dict(outputs=outputs, covariance=matrix)


def vectors(extended=False):
    """Yield named requests and independent expectations, including intentionally invalid models."""
    both = [["1", "1"], ["1", "-1"]]

    def corr(r):
        return [["1", r], [r, "1"]]

    def valid(key, jacobian, k="2", **args):
        request = dict(args, jacobian=jacobian, k=k)
        return key, request, reference(request)

    yield valid("single", [["-4"], ["0"]], "1.96", covariance=[["0.0625"]])
    for label, r in [("independent", "0"), ("positive", ".5"), ("negative", "-.5"),
                     ("perfect", "1"), ("opposite", "-1"), ("near-perfect", "0." + "9" * 28)]:
        yield valid(label, both, uncertainties=["2", "2"], correlations=corr(r))

    # Power and resistance at 12 V, 2 A. Gradients are in the covariance coordinates.
    gradients = [["2", "12"], [".5", "-3"]]
    yield valid("voltage-current", gradients, "2.5", uncertainties=[".1", ".02"], correlations=corr("-.25"))
    yield valid("voltage-current-cov", gradients, "2.5", covariance=[[".01", "-.0005"], ["-.0005", ".0004"]],
                units=[[r"\volt\tothe{2}", r"\volt\ampere"], [r"\ampere\volt", r"\ampere\tothe{2}"]])
    yield valid("milliampere", [["2", ".012"], [".5", "-.003"]], "2.5",
                covariance=[[".01", "-.5"], ["-.5", "400"]],
                units=[[r"\volt\tothe{2}", r"\volt\milli\ampere"],
                       [r"\milli\ampere\volt", r"\milli\ampere\tothe{2}"]])
    yield valid("zero-row", [["-2", "0", "1"], ["0", "1", "1"]],
                covariance=[["4", "0", "-2"], ["0", "0", "0"], ["-2", "0", "1"]])
    yield valid("all-pairs", [["1", "-2", "3"], ["4", "0", "-1"], ["1", "1", "1"]],
                covariance=[["4", "1", "-1"], ["1", "9", "2"], ["-1", "2", "16"]])
    yield valid("exact-cancellation", [["1", "-1", "1"]], "3",
                uncertainties=["1e20", "1e20", "1e-28"], correlations=[["1", "1", "0"], ["1", "1", "0"], ["0", "0", "1"]])
    yield valid("large", [["1", "-1"], ["1", "1"]], "1.5",
                uncertainties=["9007199254740993", "9007199254740992"], correlations=corr("1"))
    yield valid("zero-input", both, "1", uncertainties=["0", ".123"], correlations=corr("-1"))
    yield valid("zero-matrix", both, covariance=[["0", "0"], ["0", "0"]])
    yield valid("small-variance", [[".00001"]], covariance=[["1e-28"]])

    default = dict(covariance=corr("0"), jacobian=both, k="2")
    for key, args in [
        ("asymmetric", dict(covariance=[["1", ".5"], ["0", "1"]])),
        ("empty", dict(covariance=[])), ("ragged", dict(covariance=[["1"], ["1", "1"]])),
        ("negative-variance", dict(covariance=[["-1", "0"], ["0", "1"]])),
        ("zero-pivot", dict(covariance=[["0", ".1"], [".1", "1"]])),
        ("indefinite", dict(covariance=[["1", ".9", ".9"], [".9", "1", "-.9"], [".9", "-.9", "1"]],
                            jacobian=[["1", "0", "0"]])),
        ("incompatible", dict(units=[[r"\one", r"\volt"], [r"\volt", r"\one"]])),
        ("no-outputs", dict(jacobian=[])), ("short-row", dict(jacobian=[["1", "0"], ["0"]])),
        ("zero-k", dict(k="0")), ("negative-k", dict(k="-.1")),
    ]:
        yield key, default | args, dict(rejected=True)
    for key, u, r in [
        ("dimension", ["1"], corr("0")), ("negative-u", ["1", "-1"], corr("0")),
        ("diagonal", ["1", "2"], [["1", "0"], ["0", ".9"]]),
        ("out-of-range", ["0", "0"], corr("1.0000000000000000000000000001")),
        ("asymmetric-r", ["1", "2"], [["1", ".1"], [".2", "1"]]),
        ("masked", ["0", "0", "0"], [["1", "1", "1"], ["1", "1", "-1"], ["1", "-1", "1"]]),
    ]:
        yield key, dict(uncertainties=u, correlations=r, jacobian=[["1"] * len(u)], k="2"), dict(rejected=True)

    if extended:
        # Gram matrices of increasing dimension, with both full rank and rank-deficient cases.
        for n in range(2, 11):
            for rank in sorted({1, n - 1, n}):
                basis = [[(i + 1 if i == j else -1 if i == j + 1 else 0) for j in range(rank)] for i in range(n)]
                cov = [[str(sum(a * b for a, b in zip(x, y))) for x in basis] for y in basis]
                rows = [[str((i + j) % 5 - 2) for i in range(n)] for j in range(3)]
                yield valid(f"gram-{n}-{rank}", rows, "1.96", covariance=cov)
