"""D-SI graph completion. All historic spellings below come from SI_Format.xsd 2.3.0."""
from copy import deepcopy

from vectors import DCC, SI
from vectors.measurements import components, dependencies, real_columns, reals, region
from vectors.schematron import add, si
from vectors.schematron_metrology import payload


def inputs(doc):
    data = doc.find(".//" + DCC + "data")
    real_columns(si(add(data, "quantity"), "realListXMLList"), "QUDT")


def uncertainty(owner, kind, *, correlated=False):
    if kind == "dependenciesMU":
        dependencies(owner)
        owner.remove(owner[-1])
        return
    child = si(owner, kind)
    expanded = kind in ("expandedMU", "expandedUnc")
    legacy = kind in ("coverageInterval", "expandedUnc")
    field = ("uncertainty" if expanded else "standardUnc") if legacy else (
        "valueExpandedMU" if expanded else "valueStandardMU")
    si(child, field, "0.100" if expanded else "0.050")
    if expanded:
        si(child, "coverageFactor", "2")
    elif kind != "standardMU":
        si(child, "intervalMin", "1.100")
        si(child, "intervalMax", "1.300")
    if kind != "standardMU":
        si(child, "coverageProbability", "0.95")
    si(child, "distribution", "normal")
    if not legacy:
        si(child, "distrParameter1", "1.200")
        si(child, "distrParameter2", "0.050")
        si(child, "degreesOfFreedom", "20")
    if correlated:
        corr = si(child, "correlations")
        si(corr, "valueCorrelation", "0.250 -0.10")
        si(corr, "correlatedQuantityID", "u1 u2")


def scalar_cases():
    for kind in ("standardMU", "expandedMU", "coverageIntervalMU", "dependenciesMU"):
        doc, node = payload("real")
        si(node, "uniqueID", "result-1")
        si(node, "value", "1.200")
        si(node, "unit", r"\volt")
        uncertainty(si(node, "measurementUncertaintyUnivariate"), kind, correlated=kind != "dependenciesMU")
        inputs(doc)
        yield "scalar-" + kind, doc

    doc, node = payload("constant")
    si(node, "value", "1.2000")
    si(node, "unit", r"\volt")
    si(node, "uncertainty", "0.00500")
    si(node, "distribution", "normal")
    yield "constant-legacy", doc

    for kind in ("complex", "complexListXMLList", "realListXMLList", "realInterval", "realIntervalXMLList"):
        doc, group = payload("hybrid")
        node = si(group, kind)
        if kind.startswith("complex"):
            components(node, "QUDT", True, compact=kind.endswith("XMLList"))
        elif kind == "realListXMLList":
            real_columns(node, "SIDF")
        elif kind == "realInterval":
            si(node, "valueLowerBoundExcluded", "-1.00")
            si(node, "valueUpperBoundIncluded", "2.00")
            si(node, "unit", r"\volt")
        else:
            si(node, "valueLowerBoundExcludedXMLList", "-1.00 2.00")
            si(node, "valueUpperBoundIncludedXMLList", "1.00 3.00")
            si(node, "unitXMLList", r"\volt \volt")
        yield "hybrid-" + kind, doc


def row_cases():
    for wrapper, kinds in (
        ("listMeasurementUncertaintyUnivariate", ("standardMU", "coverageIntervalMU", "dependenciesMU",
                                                  "expandedUnc", "coverageInterval")),
        ("listUnivariateUnc", ("expandedUnc", "coverageInterval")),
    ):
        for kind in kinds:
            doc, group = payload("list")
            rows = si(group, "realList")
            si(rows, "listUnit", r"\volt")
            if wrapper == "listUnivariateUnc":
                si(rows, "listsignificantDigit", "4")
            uncertainty(si(rows, wrapper), kind)
            for value in ("1.200", "1.210"):
                si(si(rows, "real"), "value", value)
            if kind == "dependenciesMU":
                inputs(doc)
            yield wrapper + "-" + kind, doc

    doc, group = payload("list")
    rows = si(group, "realList")
    si(rows, "listUnit", r"\volt")
    for wrapper, kind in (("measurementUncertaintyUnivariate", "standardMU"),
                          ("measurementUncertaintyUnivaraite", "expandedMU"),
                          (None, "expandedUnc"), (None, "coverageInterval")):
        row = si(rows, "real")
        si(row, "value", "1.200")
        uncertainty(si(row, wrapper) if wrapper else row, kind)
    yield "row-spellings", doc

    for multi in (False, True):
        doc, series = payload("realListXMLList")
        si(series, "valueXMLList", "1.200 2.300")
        si(series, "unitXMLList", r"\volt")
        owner = si(series, "measurementUncertainty" + ("Multivariate" if multi else "Univariate") + "XMLList")
        kind = "multiDependenciesMUXMLList" if multi else "dependenciesMUXMLList"
        dependencies(si(owner, kind))
        inputs(doc)
        yield "column-" + kind, doc


def historic_region(owner, shape, dimension=2, *, compact=False):
    # The old XMLList wrapper contains an ordinary covariance matrix.
    region(owner, shape, dimension=dimension)
    old = owner[-1]
    old.tag = SI + shape + "Region" + ("XMLList" if compact else "")
    old.remove(old.find(SI + "degreesOfFreedom"))


def region_cases():
    for shape in ("ellipsoidal", "rectangular"):
        doc, node = payload("complex")
        components(node, "QUDT", False)
        historic_region(node, shape)
        yield "legacy-complex-" + shape, doc

        doc, node = payload("realListXMLList")
        real_columns(node, "SIDF")
        historic_region(node, shape, compact=True)
        yield "legacy-columns-" + shape, doc

        doc, group = payload("list")
        rows = si(group, "realList")
        reals(rows, "QUDT", True)
        historic_region(rows, shape)
        yield "legacy-real-list-" + shape, doc

        for level in ("shared", "row", "joint"):
            doc, group = payload("list")
            rows = si(group, "complexList")
            if level == "shared":
                historic_region(si(rows, "listBivariateUnc"), shape)
            for i in range(2):
                row = si(rows, "complex")
                components(row, "QUDT", False, index=i)
                if level == "row":
                    historic_region(row, shape)
            if level == "joint":
                historic_region(rows, shape, dimension=4)
            yield "legacy-" + level + "-" + shape, doc


def empty_shared_region():
    """The choice inside listBivariateUncType has minOccurs=0."""
    doc, group = payload("list")
    rows = si(group, "complexList")
    si(rows, "listBivariateUnc")
    for index in range(2):
        components(si(rows, "complex"), "QUDT", False, index=index)
    return doc


def fixtures():
    yield from scalar_cases()
    yield from row_cases()
    yield from region_cases()


def invalid_cases():
    """Mutate one choice or mandatory child at a time, outside the coverage count."""
    sources = dict(fixtures())
    for name, case, field, operation in (
        ("legacy-missing-matrix", "legacy-complex-ellipsoidal", "covarianceMatrix", "remove"),
        ("legacy-column-matrix", "legacy-columns-rectangular", "covarianceMatrix", "covarianceMatrixXMLList"),
        ("legacy-shared-matrix", "legacy-shared-rectangular", "covarianceMatrix", "remove"),
        ("legacy-two-regions", "legacy-joint-ellipsoidal", "ellipsoidalRegion", "duplicate"),
        ("legacy-row-factor", "legacy-row-rectangular", "coverageFactor", "remove"),
        ("legacy-real-list-probability", "legacy-real-list-ellipsoidal", "coverageProbability", "remove"),
        ("legacy-constant-repeat", "constant-legacy", "uncertainty", "duplicate"),
        ("legacy-list-empty", "listUnivariateUnc-expandedUnc", "expandedUnc", "remove"),
        ("row-two-choices", "row-spellings", "measurementUncertaintyUnivaraite", "duplicate"),
        ("dependencies-no-input", "column-dependenciesMUXMLList", "inputQuantityID", "remove"),
        ("dependencies-no-ids", "column-multiDependenciesMUXMLList", "inputQuantityID", "remove"),
        ("hybrid-no-phase", "hybrid-complex", "valuePhase", "remove"),
    ):
        doc = deepcopy(sources[case])
        node = doc.find(".//" + SI + field)
        if operation == "remove":
            node.getparent().remove(node)
        elif operation == "duplicate":
            node.addnext(deepcopy(node))
        else:
            node.tag = SI + operation
        yield name, doc
