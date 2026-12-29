"""Independent DCC 3.4.0-rc.4 measurement inputs for the XML path suite."""
from copy import deepcopy
from itertools import product

from lxml import etree as ET

from vectors import DCC, SI
from vectors.schematron import add, base, find, si
from vectors.schematron_metrology import payload

# Identifier literals only. No vocabulary server is needed to reproduce a case.
PIDS = {
    "QUDT": ("http://qudt.org/vocab/quantitykind/Voltage", "http://qudt.org/vocab/unit/V", "http://qudt.org/vocab/unit/RAD"),
    "SIDF": ("https://si-digital-framework.org/quantities/voltage",
             "https://si-digital-framework.org/SI/units/volt",
             "https://si-digital-framework.org/SI/units/radian"),
}
TIME = "2024-02-29T12:34:56Z"
TIMES = TIME + " 2024-02-29T12:35:56Z"


def pid(node, framework, slot, *, shared=False, compact=False):
    key = ("quantityType", "unitPid", "unitPhPid")[slot]
    if shared:
        key = "list" + key[0].upper() + key[1:]
    si(node, key + framework + ("XMLList" if compact else ""), PIDS[framework][slot])


def components(node, framework, polar, *, shared=False, compact=False, index=0):
    suffix = "XMLList" if compact else ""

    def field(name, first, second):
        si(node, name + suffix, first + " " + second if compact else (first, second)[index])

    if not compact:
        si(node, "uniqueIDXMLList", ("mag phase" if polar else "re im") if not index else
           ("mag2 phase2" if polar else "re2 im2"))
    field("label", "U1", "U2")
    if not shared:
        pid(node, framework, 0, compact=compact)
    if polar:
        field("valueMagnitude", "4.200", "0.010")
        field("valuePhase", "-0.1250", "0.2500")
    else:
        field("valueReal", "-1.250", "0.001")
        field("valueImag", "0.0300", "-2.1000")
    if not shared:
        si(node, "unit" + suffix, r"\volt")
        if polar:
            si(node, "unitPhase" + suffix, r"\radian")
        pid(node, framework, 1, compact=compact)
        if polar:
            pid(node, framework, 2, compact=compact)
    si(node, "dateTime" + suffix, TIMES if compact else TIMES.split()[index])


def region(node, shape, *, compact=False, dimension=2, polar=False):
    """Symmetric covariance with unequal variances and a negative cross term."""
    suffix = "XMLList" if compact else ""
    target = si(node, shape + "RegionMU" + suffix)
    matrix = si(target, "covarianceMatrix" + suffix)
    for col in range(dimension):
        column = si(matrix, "column" + suffix)
        values, units = [], []
        for row in range(dimension):
            value = ("0.0400" if col % 2 == 0 else "0.0900") if col == row else "-0.0100"
            unit = r"\volt\tothe{2}"
            if polar and (row % 2 or col % 2):
                unit = r"\radian\tothe{2}" if row % 2 and col % 2 else r"\volt\radian"
            if compact:
                values.append(value)
                units.append(unit)
            else:
                cell = si(column, "covariance")
                si(cell, "value", value)
                si(cell, "unit", unit)
        if compact:
            cell = si(column, "covarianceXMLList")
            si(cell, "valueXMLList", " ".join(values))
            si(cell, "unitXMLList", units[0] if len(set(units)) == 1 else " ".join(units))
    for key, value in (("coverageFactor", "2.00"), ("coverageProbability", "0.95"),
                       ("distribution", "normal"), ("degreesOfFreedom", "12")):
        si(target, key + suffix, value)


def complex_cases():
    for framework, polar in product(PIDS, (False, True)):
        name = framework.lower() + ("-polar" if polar else "-cartesian")
        shape = "ellipsoidal" if framework == "SIDF" else "rectangular"
        doc, z = payload("complex")
        components(z, framework, polar)
        region(si(z, "measurementUncertaintyBivariate"), shape, polar=polar)
        yield "complex-" + name, doc

        doc, series = payload("complexListXMLList")
        components(series, framework, polar, compact=True)
        region(si(series, "measurementUncertaintyBivariateXMLList"), shape, compact=True, polar=polar)
        yield "complex-columns-" + name, doc

        for shared in (False, True):
            doc, group = payload("hybrid")
            series = si(group, "complexList")
            si(series, "label", "Voltage")
            si(series, "dateTime", TIME)
            if shared:
                pid(series, framework, 0, shared=True)
                si(series, "listUnit", r"\volt")
                if polar:
                    si(series, "listUnitPhase", r"\radian")
                pid(series, framework, 1, shared=True)
                if polar:
                    pid(series, framework, 2, shared=True)
                region(si(series, "listMeasurementUncertaintyBivariate"), shape, polar=polar)
            for i in range(2):
                z = si(series, "complex")
                components(z, framework, polar, shared=shared, index=i)
                if not shared:
                    region(si(z, "measurementUncertaintyBivariate"), shape, polar=polar)
            yield "complex-" + ("shared-" if shared else "local-") + name, doc


def constant(parent, framework, uid, value):
    node = si(parent, "constant")
    si(node, "uniqueID", uid)
    si(node, "label", "Reference voltage")
    pid(node, framework, 0)
    si(node, "value", value)
    si(node, "unit", r"\volt")
    pid(node, framework, 1)
    si(node, "significantDigit", "6")
    si(node, "dateTime", TIME)
    si(node, "valueStandardMU", "0.00120")
    si(node, "distribution", "normal")
    si(node, "distrParameter1", "1.20000")
    si(node, "distrParameter2", "0.00120")
    si(node, "degreesOfFreedom", "20")
    return node


def constants():
    for framework in PIDS:
        doc = base()
        quantity = find(doc, "quantity")
        quantity.remove(quantity[0])
        constant(quantity, framework, "reference", "1.20000")
        yield "constant-" + framework.lower(), doc

        doc, group = payload("hybrid")
        for i, value in enumerate(("1.20000", "1.20001", "1.19999")):
            node = constant(group, framework, "u" + str(i), value)
            correlations = si(node, "correlations")
            si(correlations, "valueCorrelation", ("0.250 -0.10", "0.250 0.30", "-0.10 0.30")[i])
            si(correlations, "correlatedQuantityID", ("u1 u2", "u0 u2", "u0 u1")[i])
        yield "constants-correlated-" + framework.lower(), doc


def real_columns(series, framework):
    si(series, "uniqueIDXMLList", "u1 u2")
    si(series, "labelXMLList", "low high")
    pid(series, framework, 0, compact=True)
    si(series, "valueXMLList", "1.200 -0.350")
    si(series, "unitXMLList", r"\volt")
    pid(series, framework, 1, compact=True)
    si(series, "significantDigitXMLList", "4 3")
    si(series, "dateTimeXMLList", TIMES)


def reals(series, framework, shared):
    si(series, "label", "Series")
    si(series, "dateTime", TIME)
    if shared:
        pid(series, framework, 0, shared=True)
        si(series, "listUnit", r"\volt")
        pid(series, framework, 1, shared=True)
        si(series, "listSignificantDigit", "4")
    for i, value in enumerate(("1.200", "2.300")):
        row = si(series, "real")
        si(row, "uniqueID", "r" + str(i))
        si(row, "label", ("first", "second")[i])
        if not shared:
            pid(row, framework, 0)
        si(row, "value", value)
        if not shared:
            si(row, "unit", r"\volt")
            pid(row, framework, 1)
            si(row, "significantDigit", "4")
        si(row, "dateTime", TIMES.split()[i])


def list_cases():
    for framework in PIDS:
        name = framework.lower()
        shape = "ellipsoidal" if framework == "SIDF" else "rectangular"
        doc, rows = payload("realListXMLList")
        real_columns(rows, framework)
        region(si(rows, "measurementUncertaintyMultivariateXMLList"), shape, compact=True)
        yield "real-columns-" + name, doc

        doc, hybrid = payload("hybrid")
        group = si(hybrid, "list")
        si(group, "label", "Series")
        si(group, "dateTime", TIME)
        nested = si(group, "list")
        si(nested, "label", "Second level")
        reals(si(nested, "realList"), framework, False)
        real_columns(si(nested, "realListXMLList"), framework)
        components(si(nested, "complexListXMLList"), framework, True, compact=True)
        complex_rows = si(nested, "complexList")
        for index in range(2):
            components(si(complex_rows, "complex"), framework, False, index=index)
        yield "nested-si-" + name, doc

        doc, hybrid = payload("hybrid")
        series = si(hybrid, "realList")
        reals(series, framework, True)
        region(si(series, "measurementUncertaintyMultivariate"), shape)
        yield "real-shared-" + name, doc


def nested_dcc():
    for framework in PIDS:
        doc = base()
        data = find(doc, "data")
        data.clear()
        data.attrib.update({"id": "test-data", "refType": "data", "refId": "meter"})
        outer = add(data, "list")
        outer.attrib.update({"id": "outer", "refType": "series", "refId": "meter", "listDimension": "2"})
        add(add(outer, "name"), "content", "Channels")
        add(add(outer, "description"), "content", "Paired measurements")
        add(outer, "dateTime", TIME)
        for index in range(2):
            inner = add(outer, "list")
            inner.set("id", "channel" + str(index))
            add(inner, "dateTimeXMLList", TIMES)
            for i in range(2):
                quantity = add(inner, "quantity")
                quantity.set("index", str(i))
                quantity.set("id", f"value{index}-{i}")
                add(add(quantity, "name"), "content", "Reading " + str(i))
                add(add(quantity, "description"), "content", "Channel " + str(index))
                if index == 0:
                    constant(quantity, framework, "reference" + str(i), ("1.20000", "1.20010")[i])
                else:
                    components(si(quantity, "complex"), framework, False, index=i)
        links = add(outer, "refList")
        links.attrib.update({"id": "pairs", "refType": "pair", "index": "0"})
        add(add(links, "name"), "content", "First pair")
        add(add(links, "description"), "content", "Cross-channel references")
        for value in ("value0-0", "value1-0"):
            add(links, "ref").set("refId", value)
        yield "nested-dcc-" + framework.lower(), doc


def dependencies(parent):
    for contributions in ("0.0300 -0.0400", "0.0400 0.0300"):
        row = si(parent, "dependenciesMU")
        si(row, "valueStandardMU", "0.0500")
        si(row, "label", "x y")
        si(row, "inputQuantityID", "u1 u2")
        si(row, "valueContributionMU", contributions)
        si(row, "effectiveDegreesOfFreedom", "20")


def relationships():
    for location in ("complex", "complexList", "complexListXMLList"):
        doc, group = payload("realListXMLList")
        real_columns(group, "QUDT")
        quantity = add(group.getparent().getparent(), "quantity")
        if location == "complex":
            z = si(quantity, "complex")
            components(z, "QUDT", False)
            owner = si(z, "measurementUncertaintyBivariate")
            dependencies(si(owner, "bivariateDependenciesMU"))
        elif location == "complexList":
            series = si(si(quantity, "list"), "complexList")
            owner = si(series, "listMeasurementUncertaintyBivariate")
            dependencies(si(owner, "bivariateDependenciesMU"))
            for index in range(2):
                components(si(series, "complex"), "QUDT", False, index=index)
        else:
            series = si(quantity, "complexListXMLList")
            components(series, "QUDT", False, compact=True)
            owner = si(series, "measurementUncertaintyBivariateXMLList")
            dependencies(si(owner, "bivariateDependenciesMUXMLList"))
        yield "dependencies-" + location, doc


def pid_cases():
    for framework in PIDS:
        for location in ("real", "realInterval", "realIntervalXMLList"):
            compact = location.endswith("XMLList")
            if compact:
                doc, group = payload("hybrid")
                node = si(group, location)
            else:
                doc, node = payload(location)
            suffix = "XMLList" if compact else ""
            si(node, "label" + suffix, "reference reference2" if compact else "reference")
            if location == "real":
                pid(node, framework, 0)
                si(node, "value", "1.200")
            else:
                si(node, "valueLowerBoundIncluded" + suffix, "1.00 2.00" if compact else "1.00")
                si(node, "valueUpperBoundExcluded" + suffix, "1.10 2.10" if compact else "1.10")
            si(node, "unit" + suffix, r"\volt \volt" if compact else r"\volt")
            pid(node, framework, 1, compact=compact)
            if location != "real":
                pid(node, framework, 0, compact=compact)
            if compact:
                for slot in ("unitPid", "quantityType"):
                    p = node.find(SI + slot + framework + suffix)
                    p.text += " " + p.text
            si(node, "dateTime" + suffix, TIMES if compact else TIME)
            yield "pid-" + location + "-" + framework.lower(), doc


def method_cases():
    doc, z = payload("complex")
    components(z, "QUDT", True)
    method = find(doc, "usedMethod")
    parameters = add(method, "usedMethodQuantities")
    for i, kind in enumerate(("complex", "constant", "complexListXMLList", "realListXMLList", "hybrid")):
        parameter = add(parameters, "usedMethodQuantity")
        parameter.attrib.update({"id": "p" + str(i), "index": str(i), "refType": "parameter", "refId": "meter"})
        add(add(parameter, "name"), "content", "Parameter " + str(i))
        add(add(parameter, "description"), "content", kind)
        if kind == "constant":
            constant(parameter, "SIDF", "ref", "1.20000")
        elif kind == "realListXMLList":
            real_columns(si(parameter, kind), "QUDT")
        elif kind == "hybrid":
            reals(si(si(parameter, kind), "realList"), "SIDF", True)
        else:
            components(si(parameter, kind), "SIDF", False, compact=kind.endswith("XMLList"))
    yield "method-quantities", doc


def multivariate_lists():
    for compact, polar in product((False, True), repeat=2):
        doc, group = payload("list")
        framework = "SIDF" if polar else "QUDT"
        suffix = "XMLList" if compact else ""
        series = si(group, "complexList" + suffix)
        if compact:
            components(series, framework, polar, compact=True)
        else:
            for index in range(2):
                components(si(series, "complex"), framework, polar, index=index)
        owner = si(series, "measurementUncertaintyMultivariate" + suffix)
        region(owner, "rectangular" if polar else "ellipsoidal", dimension=4, compact=compact, polar=polar)
        yield "joint-complex-" + ("columns-" if compact else "rows-") + framework.lower(), doc


def overrides():
    doc, group = payload("list")
    rows = si(group, "realList")
    reals(rows, "QUDT", True)
    second = rows.findall(SI + "real")[1]
    # The second row overrides three inherited fields. Keep its explicit precision.
    second.find(SI + "value").text = "2.3000"
    second.insert(2, ET.Element(SI + "quantityTypeSIDF"))
    second[2].text = PIDS["SIDF"][0]
    second.insert(4, ET.Element(SI + "unitPidSIDF"))
    second[4].text = PIDS["SIDF"][1]
    second.insert(5, ET.Element(SI + "significantDigit"))
    second[5].text = "5"
    yield "real-local-overrides", doc

    doc, group = payload("list")
    series = si(group, "complexList")
    region(si(series, "listMeasurementUncertaintyBivariate"), "ellipsoidal")
    for index in range(2):
        row = si(series, "complex")
        components(row, "QUDT", False, index=index)
        if index:
            region(si(row, "measurementUncertaintyBivariate"), "rectangular")
    yield "complex-local-override", doc


def fixtures():
    yield from complex_cases()
    yield from constants()
    yield from list_cases()
    yield from nested_dcc()
    yield from relationships()
    yield from pid_cases()
    yield from method_cases()
    yield from multivariate_lists()
    yield from overrides()


def invalid_cases():
    """Single structural mutations of valid inputs. Never count them as coverage."""
    originals = dict(fixtures())

    def change(case, field, operation):
        doc = deepcopy(originals[case])
        node = doc.find(".//" + field)
        if operation == "remove":
            node.getparent().remove(node)
        elif operation == "duplicate":
            node.addnext(deepcopy(node))
        else:
            node.tag = operation
        return doc

    scalar = "complex-qudt-polar"
    for field in ("valueMagnitude", "valuePhase", "unitPhase", "coverageProbability", "covarianceMatrix"):
        yield "missing-" + field, change(scalar, SI + field, "remove")
    yield "mixed-coordinates", change(scalar, SI + "valuePhase", SI + "valueImag")
    yield "duplicate-imaginary", change("complex-sidf-cartesian", SI + "valueImag", "duplicate")
    yield "duplicate-region", change(scalar, SI + "rectangularRegionMU", "duplicate")
    yield "missing-covariance-unit", change("complex-columns-sidf-cartesian", SI + "covarianceXMLList/" + SI + "unitXMLList", "remove")
    yield "dependency-input", change("dependencies-complex", SI + "inputQuantityID", "remove")
    yield "constant-missing-value", change("constant-qudt", SI + "value", "remove")
    yield "constant-duplicate-value", change("constant-sidf", SI + "value", "duplicate")
    yield "correlation-ids", change("constants-correlated-qudt", SI + "correlatedQuantityID", "remove")
    yield "invalid-list-member", change("nested-si-qudt", SI + "realList", SI + "constant")
    yield "invalid-ref-list-member", change("nested-dcc-sidf", DCC + "ref", DCC + "quantity")
    for field in ("quantityType", "unitPid", "unitPhPid"):
        yield "abstract-" + field, change(scalar, SI + field + "QUDT", SI + field)
        doc = deepcopy(originals[scalar])
        first = doc.find(".//" + SI + field + "QUDT")
        second = ET.Element(SI + field + "SIDF")
        second.text = PIDS["SIDF"][("quantityType", "unitPid", "unitPhPid").index(field)]
        first.addnext(second)
        yield "conflicting-" + field, doc
