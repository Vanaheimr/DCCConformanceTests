"""Independent calibration expectations. Inputs and dimensional results stay decimal strings."""
from decimal import Decimal, localcontext


def mpe(compliant, systematic, limit, guard, uncertainty):
    return dict(compliant=compliant, systematic=systematic, limit=limit, guard=guard, uncertainty=uncertainty)


def evaluation(value, correction, calibration="0", *, combined=None, k="2", prefix=0,
               extrapolated=False, decision=None, explicit_zero=False):
    expanded = calibration if combined is None else combined
    has_uncertainty = explicit_zero or Decimal(expanded) != 0
    reading = dict(value=value, prefix=prefix, uncertainty=expanded if has_uncertainty else None,
                   k=k if has_uncertainty else None)
    return dict(corrected=reading, correction=correction, systematic=str(Decimal(correction).copy_negate()),
                calibration=calibration, uncertainty=expanded, k=k, extrapolated=extrapolated, mpe=decision)


def vectors(extended=False):
    """Yield (ID, inputs, expected result, exchange both D-SI formats)."""
    voltage = dict(reference=[f"({v}.00 ±{u}) V, k=2, p=0.95, dist=normal"
                              for v, u in [(100, "0.02"), (300, "0.06"), (500, "0.08")]],
                   indicated=["100.10 V", "300.30 V", "500.10 V"])
    for key, live, expected in [
        ("low", "100.10 V", evaluation("100", "-0.10", ".02")),
        ("midpoint", "200.20 V", evaluation("200", "-0.20", ".04")),
        ("knot", "300.30 V", evaluation("300", "-0.30", ".06")),
        ("scaled", "0.40020 kV", evaluation(".4", "-.00020", ".00007", prefix=3)),
        ("high", "500.10 V", evaluation("500", "-0.10", ".08")),
        ("quadrature", "(200.20 ±0.03) V, k=2, p=0.95, dist=normal",
         evaluation("200", "-.2", ".04", combined=".05")),
        ("live-standard", "(200.20 ±0.015) V", evaluation("200", "-.2", ".04", combined=".05")),
        ("live-k3", "(200200 ±45) mV, k=3", evaluation("200000", "-200", "40", combined="50", prefix=-3)),
    ]:
        yield key, dict(voltage, live=live), expected, True

    yield "extrapolate-low", dict(voltage, live="-100.10 V", extrapolate=True), evaluation(
        "-100", ".1", extrapolated=True), True
    yield "extrapolate-high", dict(voltage, live="699.90 V", extrapolate=True), evaluation(
        "700", ".1", ".10", extrapolated=True), True
    for guarded in (False, True):
        verdict = mpe(not guarded, ".2", ".2", ".16" if guarded else ".2", ".04")
        yield f"mpe-guard-{int(guarded)}", dict(voltage, live="200.20 V", percent=".1", guarded=guarded), evaluation(
            "200", "-.2", ".04", decision=verdict), True

    yield "descending-mixed-prefix", dict(reference=["0.3 kV", "-100000 mV", "100 V"],
        indicated=["302 V", "-98000 mV", "0.102 kV"], live="2 V"), evaluation("0", "-2"), True
    yield "power", dict(reference=["-2 kW", "0 W"], indicated=["-2010 W", "-10 W"],
        live="-1.01 kW"), evaluation("-1", ".01", prefix=3), True
    yield "large-integer", dict(reference=["9007199254740992 V", "9007199254740994 V"],
        indicated=["9007199254740991 V", "9007199254740993 V"], live="9007199254740992 V"), evaluation(
            "9007199254740993", "1"), True
    yield "small-current", dict(reference=["0 A", "0.0000000000000000000000000004 A"],
        indicated=["0 A", "0.0000000000000000000000000002 A"], live="0.0000000000000000000000000001 A"), evaluation(
            "2e-28", "1e-28"), True

    # Independent reference, indication and live standard uncertainties (3-4-5 triangle).
    yield "both-uncertain", dict(reference=["(1 ±0.03) A", "(3 ±0.03) A"],
        indicated=["(1100 ±40) mA", "(3.1 ±0.04) A"], live="2.1 A"), evaluation("2", "-.1", ".10"), True
    yield "indicated-only", dict(reference=["1 A", "3 A"],
        indicated=["(1100 ±30) mA, k=3", "(3.1 ±0.09) A, k=3"], live="2.1 A"), evaluation(
            "2", "-.1", ".06", k="3"), True
    yield "mixed-factors", dict(reference=["(1 ±0.03) A, k=3", "(3 ±0.06) A, k=2"],
        indicated=["1 A", "3 A"], live="2 A"), evaluation("2", "0", ".04"), True
    yield "explicit-zero", dict(reference=["1 A", "3 A"], indicated=["1 A", "3 A"],
        live="(2 ±0) A, k=2"), evaluation("2", "0", explicit_zero=True), False
    with localcontext() as ctx:
        ctx.prec = 60
        yield "non-terminating", dict(reference=["0 V", "1 V"], indicated=["0 V", "3 V"], live="1 V"), evaluation(
            str(Decimal(1) / 3), str(-Decimal(2) / 3)), False
        yield "irrational", dict(voltage, live="(200.20 ±0.04) V, k=2"), evaluation(
            "200", "-.2", ".04", combined=str(Decimal(2).sqrt() * Decimal(".04"))), False

    for key, args, expected in [
        ("boundary", dict(live="100100 mV", standard="100 V", percent="0.1"), mpe(True, ".1", ".1", ".1", "0")),
        ("over", dict(live="-100.1001 V", standard="-100 V", percent=".1"), mpe(False, "-.1001", ".1", ".1", "0")),
        ("floor", dict(live="10 mV", standard="0 V", percent="1", floor=".01"), mpe(True, ".01", ".01", ".01", "0")),
        ("exhausted", dict(live="0 A", standard="(0 ±0.02) A, k=2", percent="1", floor=".01", guarded=True),
         mpe(False, "0", ".01", "-.01", ".02")),
        ("two-sources", dict(live="(100.05 ±0.04) V, k=2", standard="(100 ±0.03) V, k=2",
                             percent=".1", guarded=True), mpe(True, ".05", ".1", ".05", ".05")),
        ("factor", dict(live="(100.03 ±0.01) A", standard="100 A", factor="3", percent=".05", guarded=True),
         mpe(False, ".03", ".05", ".02", ".03")),
    ]:
        yield "direct-" + key, args, dict(mpe=expected), False

    normal = dict(voltage, live="200.20 V")
    for key, overrides, reason in [
        ("below", dict(live="100.09 V"), "range"), ("above", dict(live="500.11 V"), "range"),
        ("wrong-dimension", dict(live="200 A"), "unit"),
        ("wrong-reference", dict(reference=["100 V", "300 A", "500 V"]), "unit"),
        ("wrong-indication", dict(indicated=["100 V", "300 V", "500 W"]), "unit"),
        ("duplicates", dict(indicated=["1 kV", "1000 V", "2 kV"]), "points"),
        ("too-short", dict(reference=["1 V"], indicated=["1 V"]), "points"),
        ("empty", dict(reference=[], indicated=[]), "points"),
        ("length", dict(indicated=["1 V", "2 V"]), "points"),
        ("zero-percent", dict(percent="0"), "limit"),
        ("negative-floor", dict(percent="1", floor="-1"), "limit"),
        ("direct-unit", dict(standard="2 W", percent="1"), "unit"),
        ("direct-zero-factor", dict(standard="200 V", percent="1", factor="0"), "limit"),
    ]:
        yield key, normal | overrides, dict(rejected=reason), False

    # Correlation order is sorted correction points followed by the live reading.
    # Reference chord slope 2, t = 1/3. Weighted point uncertainties are both 2/3 A.
    table = dict(reference=["(0 ±1) A", "(6 ±2) A"], indicated=["0 A", "3 A"])
    cancel = [["1", "-1", "0"], ["-1", "1", "0"], ["0", "0", "1"]]
    yield "gum-cancel", dict(table, live="(1000 ±100) mA", correlations=cancel), evaluation(
        "2000", "1000", "0", combined="400", prefix=-3), True
    # At the midpoint the two correction contributions total 1.5 A and the live contribution is 0.5 A.
    for sign, magnitude in (("1", "6"), ("-1", "3")):
        matrix = [["1", "1", sign], ["1", "1", sign], [sign, sign, "1"]]
        yield f"gum-live-{sign}", dict(table, live="(1.5 ±0.5) A, k=2", correlations=matrix, factor="3"), evaluation(
            "3", "1.5", "4.5", combined=magnitude, k="3"), True
    identity = [[str(int(i == j)) for i in range(3)] for j in range(3)]
    yield "gum-independent", dict(reference=["(0 ±6) V", "(2 ±8) V"], indicated=["0 V", "2 V"],
                                  live="(1 ±12) V", correlations=identity), evaluation(
        "1", "0", "10", combined="26"), True
    yield "gum-extrapolation", dict(table, live="6 A", correlations=cancel, extrapolate=True), evaluation(
        "12", "6", "10", extrapolated=True), True
    yield "gum-knot-right", dict(reference=["8 V", "0 V", "2 V"], indicated=["4 V", "0 V", "2 V"],
                                 live="(2 ±1) V", correlations=[[str(int(i == j)) for i in range(4)]
                                                              for j in range(4)]), evaluation(
        "2", "0", "0", combined="6"), True

    # At x = i + t the chord through (i, i²) and (i+1, (i+1)²) is i² + (2i+1)t.
    # Deliberately shuffle the table to exercise sorting and interior segment selection.
    indices = [4, -2, 1, 0, 3, -1, 2]
    base = dict(reference=[f"{i*i} V" for i in indices], indicated=[f"{i} V" for i in indices])
    steps = 16 if extended else 2
    for n in range(-2 * steps, 4 * steps + 1):
        i, rem = divmod(n, steps)
        x = Decimal(n) / steps
        y = i*i + (2*i+1) * Decimal(rem) / steps
        yield f"chord-{x}", dict(base, live=f"{x} V"), evaluation(str(y), str(y-x)), rem == 0
