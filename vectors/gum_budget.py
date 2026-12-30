"""JCGM 100 sections 5.2 and G.6.4. Independent rational variance attribution."""
from decimal import Decimal, localcontext
from fractions import Fraction


# mpmath 1.3.0 with mp.dps=80, 250 bisections on the regularized beta tail
# betainc(n/2, 1/2, 0, n/(n+t*t), regularized=True) = 1-p.
# For infinity use sqrt(2)*erfinv(p). Store 42 significant digits before rounding k.
FACTORS = {
    ("1", "0.95"): "12.7062047361747046460216799788420874676687",
    ("2", "0.95"): "4.30265272974946385232094389262117500818764",
    ("3", "0.95"): "3.18244630528370959272322542577986837626894",
    ("4", "0.95"): "2.77644510519779435780310484674862756393314",
    ("5", "0.95"): "2.57058183563631551469624621743963351334153",
    ("9", "0.95"): "2.2621571627982055426077696379432161685735",
    ("10", "0.95"): "2.22813885198627474839549066320180671785602",
    ("20", "0.95"): "2.08596344726586484271736086635728753655406",
    ("27", "0.95"): "2.05183051648028555615209051520571367918849",
    ("30", "0.95"): "2.04227245630123830995804223203388910168997",
    ("60", "0.95"): "2.00029782201426050450347266818436596934169",
    ("120", "0.95"): "1.9799304050824408467312770707777913504385",
    ("511", "0.95"): "1.96461722233040404124453905174839252209514",
    ("512", "0.95"): "1.96460811283019846884733790311687724313153",
    ("1000", "0.95"): "1.96233908082640848499858043670479259616352",
    ("1000000", "0.95"): "1.95996635681410703525896055675453959551924",
    ("INF", "0.95"): "1.95996398454005423552459443052055152795555",
    ("1", "0.5"): "1.0",
    ("2", "0.9"): "2.9199855803537256869606174438467472645853",
    ("7", "0.99"): "3.49948329735049392008420490647094136573731",
    ("9", "0.9545"): "2.31980944102243237043878141903455961339606",
    ("30", "0.999"): "3.64595863504202181612720097929806154046115",
    ("1", "0.999999999999"): "636619772367.581343075534529891281849838966",
    ("512", "0.999999999999"): "7.31496806924718430888274509055612129719586",
    ("INF", "0.999999999999"): "7.1305068481713244579739323406379710001841",
    ("3", "0.000000000001"): "0.00000000000136034952317566338794555925265293517231046",
}


def reference(request):
    with localcontext() as ctx:
        ctx.prec = 180

        def dec(x):
            return Decimal(x.numerator) / Decimal(x.denominator)

        c = list(map(Fraction, request["jacobian"][0]))
        if "covariance" in request:
            a = [list(map(Fraction, row)) for row in request["covariance"]]
        else:
            u = list(map(Fraction, request["uncertainties"]))
            a = [[u[i] * u[j] * Fraction(x) for j, x in enumerate(row)]
                 for i, row in enumerate(request["correlations"])]
        # Derive shares from the gradient of the variance, independently of the pair list.
        indices = range(len(c))
        allocated = [c[i] * sum(a[i][j] * c[j] for j in indices) for i in indices]
        variance = sum(allocated)
        diagonal = [c[i] ** 2 * a[i][i] for i in indices]
        pairs = [dict(first=i, second=j, covariance=str(dec(a[i][j])),
                      correlation=str(dec(a[i][j]) / dec(a[i][i]*a[j][j]).sqrt()),
                      cross=str(dec(2*c[i]*c[j]*a[i][j])))
                 for i in indices for j in range(i+1, len(c)) if a[i][j]]
        inputs = [dict(sensitivity=str(dec(c[i])), standard=str(dec(a[i][i]).sqrt()),
                       signed=str(dec(diagonal[i]).sqrt() * (-1 if c[i] < 0 else 1)),
                       diagonal=str(dec(diagonal[i])), allocated=str(dec(allocated[i])),
                       fraction=str(dec(allocated[i] / variance)) if variance else None) for i in indices]
        coverage = None
        k = Decimal(request["k"])
        if request["budget"]:
            degrees = request["budget"]["degrees"]
            p = request["budget"]["probability"]
            denominator = sum(v*v / Fraction(d) for v, d in zip(diagonal, degrees, strict=True) if d != "INF")
            effective = variance**2 / denominator if denominator else None
            table = str(int(effective)) if effective else "INF"
            coverage = dict(degrees=degrees, probability=p, table=table,
                            effective=str(dec(effective)) if effective else "INF")
            k = Decimal(FACTORS[table, p]).quantize(Decimal("1e-16"))
        return dict(budget=dict(variance=str(dec(variance)), standard=str(dec(variance).sqrt()),
                                expanded=str(dec(variance).sqrt() * k), k=str(k),
                                coverage=coverage, inputs=inputs, pairs=pairs))


def vectors(extended=False):
    def case(name, c, matrix, df=None, p="0.95", k="2", *, reject=False, u=None):
        request = dict(jacobian=[c], k=k, budget={} if df is None else dict(degrees=df, probability=p))
        if u is None:
            request["covariance"] = matrix
        else:
            request.update(uncertainties=u, correlations=matrix)
        return "budget-" + name, request, dict(rejected=True) if reject else reference(request)

    independent = [["1", "0"], ["0", "4"]]
    correlated = [["1", "1.5"], ["1.5", "4"]]
    yield case("fractional", ["1", "-1"], independent, ["10", "20"])
    yield case("known-component", ["-2", "1"], independent, ["5", "INF"])
    yield case("known-correlated", ["1", "-1"], correlated, ["INF", "INF"])
    yield case("masked", ["0", "-1"], correlated, ["1", "9"], "0.9545")
    yield case("negative-share", ["1", "-1"], correlated, k="1.75")
    yield case("negative-covariance", ["2", "-1"], [["1", "-.75"], ["-.75", "1"]], u=["1", "2"])
    yield case("cancellation", ["2", "-1"], [["1", "2"], ["2", "4"]])
    yield case("tiny", ["-0.00000000000000000001"], [["1"]], ["4"])
    yield case("irrational", ["-2", "1", "3"], [["2", "1", "-1"], ["1", "3", "0"], ["-1", "0", "4"]])
    yield case("truncated", ["1"], [["1"]], ["2.9999999999999999999999999999"])
    # Effective degrees round to 2 on both displays, but are strictly below 2.
    yield case("below-table-boundary", ["1", "1.0000000000000001"], [["1", "0"], ["0", "1"]], ["1", "1"])
    yield case("scaled", ["0.25", "-0.50"], [["16", "0"], ["0", "16"]], ["10", "20"])
    for (n, p) in FACTORS:
        if extended or n in ("1", "2", "9", "511", "512", "INF"):
            yield case(f"student-{n}-{p}", ["-1"], [["1"]], [n], p, u=["1"])
    for name, df in (("missing", ["1"]), ("extra", ["1", "2", "3"]), ("zero", ["0", "1"]),
                     ("negative", ["-1", "1"]), ("below-one", [".99", "2"])):
        yield case("invalid-" + name, ["1", "1"], independent, df, reject=True)
    for p in ("0", "1", "-.1", "1.1", "0.9999999999999", "0.0000000000001"):
        yield case("invalid-p-" + p, ["1"], [["1"]], ["1"], p, reject=True)
    yield case("invalid-correlation", ["1", "-1"], correlated, ["10", "INF"], reject=True)
    yield case("invalid-no-variance", ["0", "0"], independent, ["1", "1"], reject=True)
    yield case("invalid-width", ["1"], independent, reject=True)
    yield case("invalid-factor", ["1"], [["1"]], k="0", reject=True)
