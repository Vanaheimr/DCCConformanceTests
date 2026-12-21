"""D-SI 2.3.0 relationship mutations. Expectations are independent of the validators."""
from dataclasses import replace
from itertools import product

from vectors import SI
from vectors.schematron import add, case, complete, find, relative, remove, scalar, si, table


def example(key, document, local="", upstream="", model=False):
    return replace(case("met-" + key, document, local, upstream), model=model)


def payload(name):
    doc = complete()
    quantity = find(doc, "quantity")
    remove(quantity[0])
    return doc, si(quantity, name)


def intervals():
    for left, right in product(("Included", "Excluded"), repeat=2):
        closed = left == right == "Included"
        for key, lo, hi, issue in [
            ("ordered", "-1.0", "2", ""),
            ("equal", "2.0", "2", "" if closed else "RANGE-EMPTY"),
            ("reversed", "3", "2", "RANGE-ORDER"),
            ("signed-zero", "-0E+3", "+0.0", "" if closed else "RANGE-EMPTY"),
            ("tiny", "2E-500", "1e-500", "RANGE-ORDER"),
            ("wide", "-1.1e+300", "-11e299", "" if closed else "RANGE-EMPTY"),
            ("unknown", "NaN", "-100", ""),
            ("precise", "1.000000000000000000000000000000001", "1", "RANGE-ORDER"),
        ]:
            doc, interval = payload("realInterval")
            si(interval, "valueLowerBound" + left, lo)
            si(interval, "valueUpperBound" + right, hi)
            si(interval, "unit", r"\volt")
            typed = key in ("ordered", "equal", "reversed")
            row = example(f"range-{left}-{right}-{key}", doc, issue, model=typed)
            yield replace(row, ts_rejects_interval=typed and bool(issue))

    for key, lo, hi, units, issue in [
        ("ordered", "1 4", "2 5", r"\volt", ""),
        ("short", "1 4", "2", r"\volt", "RANGE-COUNT"),
        ("long", "1", "2 5", r"\volt", "RANGE-COUNT"),
        ("reversed", "0 6", "1 5", r"\volt", "RANGE-ORDER"),
        ("empty", "0 5", "1 5", r"\volt", "RANGE-EMPTY"),
        ("combined", "4 5", "1 5", r"\volt", "RANGE-ORDER RANGE-EMPTY"),
        ("units", "0 4 6", "1 5 7", r"\volt \ampere", "RANGE-UNITS"),
        ("mixed", "NaN -2 1", "NaN -3 1e1", r"\volt", "RANGE-ORDER"),
    ]:
        doc, group = payload("hybrid")
        interval = si(group, "realIntervalXMLList")
        si(interval, "valueLowerBoundIncludedXMLList", lo)
        si(interval, "valueUpperBoundExcludedXMLList", hi)
        si(interval, "unitXMLList", units)
        yield example("ranges-" + key, doc, issue, "UNIT-COUNT UNIT-REPEATED" if key == "units" else "")

    for legacy in (False, True):
        for key, x, lo, hi, issue in [
            ("inside", "0.5", "-1", "1", ""), ("left", "-1", "-1", "1", ""),
            ("right", "1", "-1", "1", ""), ("point", "0", "0.0", "0", ""),
            ("above", "2", "-1", "1", "MU-OUTSIDE"), ("below", "-2", "-1", "1", "MU-OUTSIDE"),
            ("reversed", "1", "2", "-1", "MU-ORDER"), ("missing", "NaN", "-2", "0", ""),
            ("unknown", "2", "NaN", "1", ""), ("exponent", "-1e-500", "0", "1e-500", "MU-OUTSIDE"),
            ("exact", "9007199254740993", "9007199254740992", "9007199254740992", "MU-OUTSIDE"),
        ]:
            doc = scalar(x)
            real = doc.find(".//" + SI + "real")
            mu = si(real, "coverageInterval") if legacy else si(si(real, "measurementUncertaintyUnivariate"), "coverageIntervalMU")
            si(mu, "standardUnc" if legacy else "valueStandardMU", "0.1")
            si(mu, "intervalMin", lo)
            si(mu, "intervalMax", hi)
            si(mu, "coverageProbability", "0.95")
            yield example(f"coverage-{int(legacy)}-{key}", doc, issue,
                          model=not legacy and key not in ("missing", "unknown", "exponent"))
    for kind in ("interval", "legacy-interval"):
        for key, lo, hi, issue in [
            ("shared", "0", "4", ""), ("shared-min", "0", "1 2 3", ""),
            ("shared-max", "1 2 3", "3", ""), ("outside", "0", "1 2 2.9", "MU-OUTSIDE"),
            ("reversed", "0 3 2", "1 2 3", "MU-ORDER"),
            ("mixed", "0 3 2", "0 2 3", "MU-ORDER MU-OUTSIDE"),
            ("nan", "0 NaN 3", "1 NaN 4", ""),
            ("short", "0 9", "1 2 3", "MU-PARAMETERS"),
        ]:
            doc = table(kind=kind)
            doc.find(".//" + SI + "intervalMinXMLList").text = lo
            doc.find(".//" + SI + "intervalMaxXMLList").text = hi
            yield example(f"coverage-{kind}-{key}", doc, issue)


def metadata():
    for field, value in [("significantDigit", "-2"), ("label", "A"),
                         ("dateTime", "2024-02-29T12:00:00Z"),
                         ("unitPidSIDF", "https://si-digital-framework.org/SI/units/volt")]:
        for count in (1, 2, 3, 4):
            doc = table(values="4 5 6")
            series = doc.find(".//" + SI + "realListXMLList")
            node = si(series, field + "XMLList", " ".join([value] * count))
            if field == "label":
                series.insert(0, node)
            yield example(f"metadata-{field}-{count}", doc, "" if count in (1, 3) else "SERIES-METADATA")
    for key, values, issue in [("aligned", "a b c", ""), ("reused", "a b a", "SERIES-IDS"),
                               ("shared", "a", "SERIES-IDS"), ("extra", "a b c d", "SERIES-IDS")]:
        doc = table()
        series = doc.find(".//" + SI + "realListXMLList")
        series.insert(0, si(series, "uniqueIDXMLList", values))
        yield example("ids-" + key, doc, issue)
    for field in ("distrParameter1", "distrParameter2", "degreesOfFreedom"):
        for size in (1, 2, 3):
            doc = table(kind="expanded")
            si(doc.find(".//" + SI + "expandedMUXMLList"), field + "XMLList", " ".join(["5"] * size))
            yield example(f"parameters-{field}-{size}", doc, "MU-PARAMETERS" if size == 2 else "")
    for vector in (False, True):
        for mask in range(1, 8):
            doc = relative(table() if vector else scalar(), ".025", vector)
            rel = find(doc, "relativeUncertainty")
            for bit, (field, value) in enumerate([("coverageFactor", "2"), ("coverageProbability", "0.95"),
                                                  ("distribution", "normal")]):
                if mask & (1 << bit):
                    si(rel, field + ("XMLList" if vector else ""), value)
            yield example(f"relative-{int(vector)}-{mask}", doc, "" if mask == 7 else "REL-COVERAGE")


def coordinates():
    for key, ids, issue in [("two", "x y", ""), ("one", "x", "COMPLEX-IDS"),
                            ("three", "x y z", "COMPLEX-IDS"), ("reused", "x x", "COMPLEX-IDS")]:
        doc, z = payload("complex")
        si(z, "uniqueIDXMLList", ids)
        si(z, "valueReal", "-1")
        si(z, "valueImag", "-2")
        si(z, "unit", r"\volt")
        yield example("complex-ids-" + key, doc, issue)

    for key, magnitude, issue in [("positive", "4", ""), ("negative", "-4", "POLAR-SIGN"),
                                  ("signed-zero", "-0.00", ""), ("nan", "NaN", ""),
                                  ("underflow", "-1e-500", "POLAR-SIGN")]:
        doc, z = payload("complex")
        si(z, "valueMagnitude", magnitude)
        si(z, "valuePhase", "-0.01")
        si(z, "unit", r"\volt")
        si(z, "unitPhase", r"\radian")
        yield example("magnitude-" + key, doc, issue, model=key in ("positive", "negative"))
    for polar in (False, True):
        for key, second, units, count, issue in [
            ("aligned", "1 2 3", r"\volt", 1, ""),
            ("short", "1 2", r"\volt", 1, "COMPLEX-COUNT"),
            ("long", "1 2 3 4", r"\volt", 1, "COMPLEX-COUNT"),
            ("units", "1 2 3", r"\volt \ampere", 1, "COMPLEX-UNITS"),
            ("metadata", "1 2 3", r"\volt", 2, "SERIES-METADATA"),
            ("negative", "-1 -2 -3", r"\volt", 3, "POLAR-SIGN" if polar else ""),
        ]:
            doc, z = payload("complexListXMLList")
            si(z, "labelXMLList", " ".join(["z"] * count))
            si(z, "valueMagnitudeXMLList" if polar else "valueRealXMLList", "1 -2 3" if key == "negative" else "1 2 3")
            si(z, "valuePhaseXMLList" if polar else "valueImagXMLList", second)
            si(z, "unitXMLList", units)
            if polar:
                si(z, "unitPhaseXMLList", r"\radian")
            yield example(f"complex-{int(polar)}-{key}", doc, issue, "UNIT-COUNT UNIT-REPEATED" if key == "units" else "")

    for polar in (False, True):
        for shared, local in product((False, True), repeat=2):
            doc, group = payload("list")
            series = si(group, "complexList" if polar else "realList")
            if shared:
                si(series, "listUnit", r"\volt")
                if polar:
                    si(series, "listUnitPhase", r"\radian")
            for index in range(2):
                item = si(series, "complex" if polar else "real")
                si(item, "valueMagnitude" if polar else "value", str(index))
                if polar:
                    si(item, "valuePhase", "0")
                if local:
                    si(item, "unit", r"\volt")
                    if polar:
                        si(item, "unitPhase", r"\radian")
            errors = "LIST-UNIT LIST-PHASE " if polar else "LIST-UNIT "
            yield example(f"list-{int(polar)}-{int(shared)}-{int(local)}", doc, errors * 2 if shared == local else "")


def dependencies():
    for corr in (False, True):
        for key, ids, values, issue in [
            ("pair", "a b", "1 -1", ""), ("single", "a", "0", ""),
            ("unknown", "a b", "NaN NaN", ""), ("short", "a b", ".2", "COUNT"),
            ("extra", "a", ".2 .3", "COUNT"), ("duplicate", "a a", ".1 .1", "DUPLICATE"),
            ("external", "a external", ".1 .3", "EXTERNAL"), ("case", "A", "1", "EXTERNAL"),
            ("self", "result", "1", "" if corr else "SELF"),
        ]:
            doc, group = payload("list")
            series = si(group, "realList")
            si(series, "listUnit", r"\volt")
            for identifier in ("a", "b", "result"):
                real = si(series, "real")
                si(real, "uniqueID", identifier)
                si(real, "value", "1")
                parent = si(real, "measurementUncertaintyUnivariate")
                if identifier == "result" and not corr:
                    dep = si(parent, "dependenciesMU")
                    si(dep, "inputQuantityID", ids)
                    si(dep, "valueContributionMU", values)
                else:
                    standard = si(parent, "standardMU")
                    si(standard, "valueStandardMU", ".1")
                    si(standard, "distribution", "normal")
                    si(standard, "degreesOfFreedom", "10")
                    if identifier == "result":
                        targets = si(standard, "correlations")
                        si(targets, "valueCorrelation", values)
                        si(targets, "correlatedQuantityID", ids)
            prefix = "CORR" if corr else "DEP"
            yield example(prefix.lower() + "-" + key, doc, prefix + "-" + issue if issue else "")


def covariance(compact, columns, parameter=None, split=False, rectangular=False, dimension=None):
    if compact:
        doc = table(values=" ".join(str(i + 1) for i in range(dimension or 2)))
        parent = doc.find(".//" + SI + "realListXMLList")
        owner = si(parent, "measurementUncertaintyMultivariateXMLList")
    elif dimension is not None:
        doc, group = payload("hybrid")
        parent = si(group, "realList")
        si(parent, "listUnit", r"\volt")
        for i in range(dimension):
            si(si(parent, "real"), "value", str(i + 1))
        owner = si(parent, "measurementUncertaintyMultivariate")
    else:
        doc, parent = payload("complex")
        si(parent, "valueReal", "1")
        si(parent, "valueImag", "2")
        si(parent, "unit", r"\volt")
        owner = si(parent, "measurementUncertaintyBivariate")
    suffix = "XMLList" if compact else ""
    region = si(owner, ("rectangular" if rectangular else "ellipsoidal") + "RegionMU" + suffix)
    matrix = si(region, "covarianceMatrix" + suffix)
    for values in columns:
        col = si(matrix, "column" + suffix)
        for part in (values.split() if split or not compact else [values]):
            cell = si(col, "covariance" + suffix)
            si(cell, "value" + suffix, part)
            si(cell, "unit" + suffix, r"\volt\tothe{2}")
    for field, value in [("coverageFactor", "2"), ("coverageProbability", "0.95"),
                         ("distribution", "normal"), ("degreesOfFreedom", "10")]:
        si(region, field + suffix, value + " " + value if parameter == field else value)
    return doc


def matrices():
    for compact in (False, True):
        for key, columns, issue in [
            ("identity", ("1 0", "0 1"), ""),
            ("singular", ("1 -2", "-2 4"), ""),
            ("equivalent", ("1.0 .001", "1e-3 2"), ""),
            ("unknown", ("1 NaN", "NaN 1"), "COV-PSD-UNKNOWN"),
            ("ragged", ("1 .5", ".5"), "COV-SQUARE"),
            ("dimension", ("1",), "COV-DIMENSION"),
            ("negative", ("-1 0", "0 1"), "COV-DIAGONAL"),
            ("negative-tiny", ("1 0", "0 -1e-500"), "COV-DIAGONAL"),
            ("asymmetric", ("2 .1", ".2 2"), "COV-SYMMETRY"),
            ("precise", ("1 .100000000000000000000001", ".1 1"), "COV-SYMMETRY"),
            ("bound", ("1 2.000000000000000000000001", "2.000000000000000000000001 4"), "COV-BOUND"),
            ("negative-bound", ("1 -3", "-3 4"), "COV-BOUND"),
            ("tiny-bound", ("1e-500 2e-500", "2e-500 1e-500"), "COV-BOUND"),
            ("huge-bound", ("1e500 -1e500", "-1e500 1e500"), ""),
            ("zero", ("0 0", "0 0"), ""),
            ("combined", ("1 0", "2 1"), "COV-SYMMETRY COV-BOUND"),
        ]:
            yield example(f"cov-{int(compact)}-{key}", covariance(compact, columns), issue)
    for field in ("coverageFactor", "coverageProbability", "distribution", "degreesOfFreedom"):
        yield example("region-" + field, covariance(True, ("1 0", "0 1"), field, rectangular=True), "REGION-PARAMETERS")
    yield example("cov-chunks", covariance(True, ("4 -1", "-1 2"), split=True))
    yield example("cov-chunks-reverse", covariance(True, ("4 -1", "1 2"), split=True), "COV-SYMMETRY")


def psd_matrices():
    """Symmetric matrices passing every pairwise bound. Expectations use exact signs."""
    yield "zero", ("0 0 0", "0 -0.0 0", "0 0 0"), True
    yield "zero-first", ("0 0 0", "0 2 -1", "0 -1 1"), True
    yield "zero-middle", ("4 0 2", "0 0 0", "2 0 1"), True
    yield "rank-one", ("1 -2 3", "-2 4 -6", "3 -6 9"), True
    yield "singular", ("2 1 1", "1 1 0", "1 0 1"), True
    yield "definite", ("7 -2 1", "-2 6 3", "1 3 4"), True
    yield "frustrated", ("1 1 1", "1 1 -1", "1 -1 1"), False
    yield "zero-residual", ("4 2 0", "2 1 1", "0 1 2"), False
    yield "skip-valid", ("4 2 2 2", "2 1 1 1", "2 1 3 1", "2 1 1 5"), True
    yield "skip-invalid", ("4 2 2 2", "2 1 1 1", "2 1 3 -2", "2 1 -2 5"), False
    # Leading principal minors are all nonnegative, yet the last 3x3 block fails.
    yield "hidden", ("0 0 0 0", "0 1 1 1", "0 1 1 -1", "0 1 -1 1"), False
    # Two negative eigenvalues give a positive determinant.
    yield "positive-determinant", ("1 1 1 0 0 0", "1 1 -1 0 0 0", "1 -1 1 0 0 0",
                                   "0 0 0 1 1 1", "0 0 0 1 1 -1", "0 0 0 1 -1 1"), False
    # Equicorrelation family. The final eigenvalue is d - (n-1), all others d + 1.
    for n in (3, 4, 5, 6, 8):
        for offset, label in ((-1, "negative"), (0, "singular"), (1, "positive")):
            d = str(n - 1 + offset)
            columns = tuple(" ".join(d if i == j else "-1" for j in range(n)) for i in range(n))
            yield f"equicorr-{n}-{label}", columns, offset >= 0
    for label, cross, valid in [
        ("below", "-0.4999999999999999999999999999", True),
        ("boundary", "-.5000", True),
        ("above", "-0.5000000000000000000000000001", False),
        ("beyond-decimal", "-0.50000000000000000000000000000000000001", False),
    ]:
        yield label, tuple(" ".join("1" if i == j else cross for j in range(3)) for i in range(3)), valid
    # Positive diagonal congruence preserves inertia, including very distant scales.
    for label, powers in [("tiny", (-250,)*3), ("huge", (250,)*3), ("spread", (-250, 0, 250))]:
        for d in (1, 2):
            yield f"{label}-{d}", tuple(
                " ".join(f"{d if i == j else -1}E{x+y}" for j, y in enumerate(powers))
                for i, x in enumerate(powers)), d == 2


def psd_cases():
    for compact in (False, True):
        for key, columns, valid in psd_matrices():
            typed = key not in {"beyond-decimal", "boundary"} and not key.startswith(("tiny-", "huge-", "spread-"))
            doc = covariance(compact, columns, dimension=len(columns), split=compact and key.startswith("skip-"),
                             rectangular=key.startswith("equicorr"))
            yield example(f"psd-{int(compact)}-{key}", doc, "" if valid else "COV-PSD", model=typed)

        for key, d, issue in [("mixed", "2", ""), ("mixed-invalid", "1", "COV-PSD"),
                              ("incompatible", "1", "COV-PSD-UNKNOWN")]:
            columns = (f"{d} -1 -1", f"-1 {d} -1", f"-1 -1 {d}")
            doc = covariance(compact, columns, dimension=3, split=True)
            suffix = "XMLList" if compact else ""
            matrix = doc.find(".//" + SI + "covarianceMatrix" + suffix)
            units = [r"\volt", r"\ampere", r"\second"]
            series = doc.find(".//" + SI + "realList" + suffix)
            if compact:
                series.find(SI + "unitXMLList").text = " ".join(units)
            else:
                remove(series.find(SI + "listUnit"))
                for item, unit in zip(series.findall(SI + "real"), units, strict=True):
                    si(item, "unit", unit)
            for i, col in enumerate(matrix):
                for j, cell in enumerate(col):
                    unit = units[i] + (r"\tothe{2}" if i == j else units[j])
                    if key == "incompatible" and i == 2 and j == 1:
                        unit = r"\metre"
                    cell.find(SI + "unit" + suffix).text = unit
            yield example(f"psd-{int(compact)}-{key}", doc, issue, "UNIT-REPEATED" if compact else "", model=True)

    for d in (1, 2):
        scales = (-9000000, 0, 9000000)
        columns = tuple(" ".join(f"{d if i == j else -1}e{x+y}" for j, y in enumerate(scales))
                        for i, x in enumerate(scales))
        yield example(f"psd-extreme-{d}", covariance(True, columns, dimension=3), "COV-PSD" if d == 1 else "")

    for name, diagonal, issue in [("shared-scale", "1e9000000", "COV-PSD"),
                                  ("scale-limit", "1e9000000", "COV-PSD-UNKNOWN")]:
        off = "-1e9000000" if name == "shared-scale" else "-1"
        columns = tuple(" ".join(diagonal if i == j else off for i in range(3)) for j in range(3))
        yield example("psd-" + name, covariance(True, columns, dimension=3), issue)


def hybrids():
    for prefix, exp in [
        ("quecto", -30), ("ronto", -27), ("yocto", -24), ("zepto", -21), ("atto", -18),
        ("femto", -15), ("pico", -12), ("nano", -9), ("micro", -6), ("milli", -3), ("centi", -2),
        ("deci", -1), ("deca", 1), ("hecto", 2), ("kilo", 3), ("mega", 6), ("giga", 9),
        ("tera", 12), ("peta", 15), ("exa", 18), ("zetta", 21), ("yotta", 24), ("ronna", 27), ("quetta", 30),
    ]:
        for correct in (True, False):
            doc, hybrid = payload("hybrid")
            for value, unit in [("-2.5", r"\volt"), (("-25" if correct else "-24") + "e" + str(-exp-1), "\\" + prefix + r"\volt")]:
                real = si(hybrid, "real")
                si(real, "value", value)
                si(real, "unit", unit)
            yield example(f"hybrid-{prefix}-{int(correct)}", doc, "" if correct else "HYBRID-VALUE")
    for key, parts, issue in [
        ("duplicate", [("1", r"\volt"), ("1", r"\volt")], "HYBRID-UNITS"),
        ("different", [("1", r"\volt"), ("1", r"\ampere")], "HYBRID-DIMENSION"),
        ("mixed", [("1", r"\volt"), ("1000", r"\milli\volt"), ("0.001", r"\kilo\volt")], ""),
        ("nan", [("NaN", r"\metre"), ("1", r"\centi\metre")], ""),
        ("signed-zero", [("-0.0", r"\second"), ("0", r"\milli\second")], ""),
        ("tiny", [("1e-500", r"\watt"), ("9e-498", r"\milli\watt")], "HYBRID-VALUE"),
        ("exact", [("1", r"\volt"), ("1000.00000000000000000000001", r"\milli\volt")], "HYBRID-VALUE"),
        ("compound", [("1", r"\metre\tothe{2}"), ("0.000001", r"\kilo\metre\tothe{2}")], ""),
        ("custom", [("1", "|ticks"), ("1", "|counts")], "HYBRID-SI"),
    ]:
        doc, hybrid = payload("hybrid")
        for value, unit in parts:
            real = si(hybrid, "real")
            si(real, "value", value)
            si(real, "unit", unit)
        if key == "custom":
            statements = add(find(doc, "administrativeData"), "statements")
            for _, unit in parts:
                statement = add(statements, "statement")
                add(statement, "nonSIDefinition", "Custom representation")
                add(statement, "nonSIUnit", unit)
        yield example("hybrid-" + key, doc, issue, model=key in ("mixed", "different", "duplicate"))
    for n in (1, 2, 3):
        doc, hybrid = payload("hybrid")
        for vals, unit in [("1 2", r"\volt"), (" ".join(["1000", "2000", "3000"][:n]), r"\milli\volt")]:
            series = si(hybrid, "realListXMLList")
            si(series, "valueXMLList", vals)
            si(series, "unitXMLList", unit)
        yield example("hybrid-series-" + str(n), doc, "" if n == 2 else "HYBRID-COUNT")


def metrology_cases():
    yield from intervals()
    yield from metadata()
    yield from coordinates()
    yield from dependencies()
    yield from matrices()
    yield from psd_cases()
    yield from hybrids()
