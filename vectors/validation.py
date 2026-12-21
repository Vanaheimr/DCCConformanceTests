"""JCGM 101 section 8. Independent endpoint calculations and adaptive simulations."""
from decimal import Decimal as D, localcontext

from vectors.monte_carlo import reference as simulate


def comparison(estimate, expanded, lower, upper, standard, digits):
    u = D(standard)
    rounded = u.quantize(D(1).scaleb(u.adjusted() - digits + 1))
    delta = D(".5").scaleb(rounded.adjusted() - digits + 1) if u else D(0)
    lo, hi = estimate - expanded, estimate + expanded
    dl, dh = abs(lo - D(lower)), abs(hi - D(upper))
    return dict(gumLower=str(lo), gumUpper=str(hi), dl=str(dl), dh=str(dh),
                delta=str(delta), agree=max(dl, dh) <= delta)


def reference(request):
    with localcontext() as ctx:
        ctx.prec = 78
        estimate = D(request["estimate"])
        expanded = abs(D(request["sensitivity"]) * D(request["inputU"])) * D(request["k"])
        if "bounds" in request:
            lower, upper = request["bounds"]
            return dict(comparison=comparison(estimate, expanded, lower, upper, request["u"], request["digits"]))
        mc, _ = simulate(request, validation=True)
        result = comparison(estimate, expanded, mc["lower"], mc["upper"], mc["u"], request["digits"])
        status = "validated" if result["agree"] else "notValidated"
        if not mc["converged"]:
            status = "inconclusive"
        return dict(comparison=result, mc=mc, status=status, validated=status == "validated")


def vectors(extended=False):
    base = dict(probability="0.95", digits=2, estimate="0", inputU="2", sensitivity="1", k="1.96")
    # Intervals as given in the first adaptive rows of JCGM 101 tables 2 and 3.
    dsi = dict(base, u="2", bounds=["-3.92", "3.93"])
    for key, args in [
        ("table-2", dict(capture=True)),
        ("table-3", dict(bounds=["-3.88", "3.89"], capture=True)),
        ("equal-limit", dict(bounds=["-3.97", "3.87"], capture=True)),
        ("lower-outside", dict(bounds=["-3.9700000000000000000000000001", "3.92"], capture=True)),
        ("upper-outside", dict(bounds=["-3.92", "3.8699999999999999999999999999"], capture=True)),
        ("one-digit", dict(digits=1, bounds=["-3.5", "4.42"])),
        ("mc-scale", dict(u=".1", bounds=["-3.92", "3.93"])),
        ("carry", dict(u="9.95", bounds=["-3.92", "4.42"])),
        ("large-offset", dict(estimate="100000000000000000000", bounds=["99999999999999999996.08",
                                                                         "100000000000000000003.92"])),
        ("tiny", dict(inputU="1e-25", u="1e-25", k="1", bounds=["-1.05e-25", "1.05e-25"])),
        ("constant-miss", dict(inputU="0", u="0", bounds=["0", "1e-28"])),
    ]:
        yield key, dsi | args, False
    for key, args in [
        ("wrong-unit", dict(mcUnit=r"\milli\volt")), ("probability-mismatch", dict(mcP=".90")),
        ("reversed", dict(bounds=["1", "-1"])), ("no-tail", dict(probability="1")),
        ("invalid-digits", dict(digits=3)),
    ]:
        yield key, dsi | args, True

    run = dict(base, inputU="1", interval="symmetric", maxBatches=2, model="shift", shift="0", k="1", seed="42")
    for key, args in [
        ("exact", dict(capture=True)), ("at-stop", dict(shift=".01")),
        ("budget", dict(shift=".02", capture=True)), ("stabilizes", dict(shift=".02", maxBatches=5)),
        ("different", dict(estimate="-.051", capture=True)),
        ("constant", dict(model="constant", estimate="17.125", inputU="0")),
        ("gaussian", dict(model="normal", k="1.96", digits=1, capture=True, maxBatches=5)),
        ("nonlinear", dict(model="square", sensitivity="0", k="1.96", digits=1, maxBatches=6,
                           interval="shortest", capture=True)),
    ]:
        yield key, run | args, False
    if extended:
        for key, args in [
            ("tail", dict(probability=".995", shift="0")),
            ("uniform", dict(model="rectangular", inputU=".5773502691896257645", k="1.96", maxBatches=5, digits=1)),
            ("gaussian-budget", dict(model="normal", k="1.96", maxBatches=3)),
            ("square-symmetric", dict(model="square", sensitivity="0", k="1.96", maxBatches=5, digits=1)),
            ("negative-sensitivity", dict(sensitivity="-1", estimate="-.05", interval="shortest")),
        ]:
            yield key, run | args, False
    for key, args in [
        ("budget-small", dict(maxBatches=1)), ("digits", dict(digits=0)),
        ("zero-p", dict(probability="0")), ("shape", dict(interval="other")), ("factor", dict(k="0")),
    ]:
        yield key, run | args, True
