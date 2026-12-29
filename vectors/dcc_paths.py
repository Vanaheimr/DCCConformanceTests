"""Independent DCC 3.4.0-rc.4 inputs for the remaining DCC-owned transitions."""
from copy import deepcopy

from lxml import etree as ET

from vectors import DCC, SI
from vectors.measurements import components, real_columns
from vectors.schematron import add, base, find, relative, si

LINK = "https://example.org/dcc/"
TYPES = "lab:reading lab:reference"


def certificate():
    doc = base()
    find(doc, "software").set("id", "app")
    return doc


def refs(node, key, *, typed=True):
    """Two distinct targets in non-document order. The text and item lists omit refType."""
    node.set("id", key)
    node.set("refId", "meter app")
    if typed:
        node.set("refType", TYPES)
    return node


def text(parent, field, value):
    group = add(parent, field)
    add(group, "content", value).set("lang", "en")
    return group


def named(parent, field, value):
    node = add(parent, field)
    text(node, "name", value)
    return node


def attachment(parent, field):
    file = named(parent, field, "Instrument record")
    text(file, "description", "Four binary octets")
    add(file, "fileName", "record.bin")
    add(file, "mimeType", "application/octet-stream")
    add(file, "dataBase64", "AP+AQQ==")
    return file


def contact(parent, field):
    node = named(parent, field, "Reference laboratory")
    add(node, "eMail", "lab@example.org")
    add(node, "phone", "+49 123 00001")
    add(node, "fax", "+49 123 00002")
    add(node, "link", LINK + "lab")
    loc = add(node, "location")
    add(loc, "postOfficeBox", "042")
    add(loc, "city", "Jena")
    text(loc, "further", "Room 12")
    attachment(node, "descriptionData")
    return node


def report(parent, field):
    node = add(parent, field)
    text(node, "referral", "Reference certificate")
    add(node, "referralID", "LAB-0042")
    add(node, "procedure", "SHA-256")
    add(node, "value", "0123456789abcdef" * 4)
    text(node, "description", "Archived certificate")
    return node


def admin_cases():
    doc = certificate()
    title = refs(find(doc, "reportTitle"), "title", typed=False)
    refs(title[0], "title-de")
    refs(title[1], "title-en").set("refId", "app meter")
    refs(find(doc, "identification"), "serial")
    refs(find(doc, "performanceLocation"), "facility")
    soft = find(doc, "software")
    soft.set("refId", "meter")
    soft.set("refType", TYPES)
    refs(text(soft, "description", "Calibration software"), "version-note")
    yield "localized-references", doc

    doc = certificate()
    admin = find(doc, "administrativeData")
    entry = named(add(admin, "refTypeDefinitions"), "refTypeDefinition", "Laboratory vocabulary")
    entry.set("refType", "lab:definition")
    text(entry, "description", "Local measurement terms")
    add(entry, "namespace", "lab")
    add(entry, "link", LINK + "vocabulary")
    add(entry, "release", "1.0")
    add(entry, "value", "reading")
    add(entry, "procedure", "Controlled vocabulary")
    core = find(doc, "coreData")
    amendment = refs(add(core, "reportAmendedSubstituted"), "amended")
    add(amendment, "typeOfChange", "substituted")
    add(amendment, "replacedUniqueIdentifier", "LAB-0042")
    refs(report(core, "previousReport"), "previous")
    yield "amendment-and-vocabulary", doc

    doc = certificate()
    items = refs(find(doc, "items"), "devices", typed=False)
    item = find(doc, "item")
    item.addprevious(text(items, "description", "Calibration batch"))
    item.addprevious(refs(contact(items, "owner"), "owner"))
    item.addprevious(refs(contact(items, "manufacturer"), "factory"))
    item.set("refId", "owner app")
    item.set("refType", TYPES)
    serials = find(item, "identifications")
    serials.addprevious(text(item, "description", "DC voltmeter"))
    serials.addprevious(contact(item, "owner"))
    yield "owners-and-manufacturer", doc

    doc = certificate()
    location = find(doc, "location")
    coords = refs(add(location, "positionCoordinates"), "coordinates")
    add(coords, "positionCoordinateSystem", "WGS84")
    add(coords, "reference", "EPSG:4979")
    text(coords, "declaration", "Laboratory position")
    for number, (value, unit) in enumerate((("50.892410", r"\degree"), ("11.6100", r"\degree"), ("152.00", r"\metre")), 1):
        real(add(coords, "positionCoordinate" + str(number)), value, unit)
    add(coords, "link", LINK + "site")
    person = refs(find(doc, "respPerson"), "signatory")
    text(person, "description", "Responsible engineer")
    add(person, "role", "Reviewer")
    for field, value in (("Seal", "true"), ("Signature", "false"), ("TimeStamp", "true")):
        add(person, "cryptElectronic" + field, value)
    yield "location-and-signatory", doc

    doc = certificate()
    statement = refs(named(add(find(doc, "administrativeData"), "statements"), "statement", "Calibration status"), "status")
    text(statement, "description", "Scale applies only at this site")
    add(statement, "reference", "WI-1")
    add(statement, "reference", "WI-2")
    add(statement, "link", LINK + "instructions")
    add(statement, "valid", "true")
    contact(statement, "respAuthority")
    text(add(statement, "data"), "text", "Local scale")
    add(statement, "nonSIDefinition", "One division equals one millivolt")
    add(statement, "nonSIUnit", "division")
    add(add(statement, "location"), "city", "Jena")
    yield "statement-authority", doc


def real(node, value="1.200", unit=r"\volt"):
    si(node, "value", value)
    si(node, "unit", unit)


def primitive(parent, kind):
    if kind == "noQuantity":
        text(parent, kind, "Below detection limit")
    elif kind == "charsXMLList":
        add(parent, kind, "OK LOW OK")
    elif kind in ("complex", "complexListXMLList"):
        components(si(parent, kind), "QUDT", False, compact=kind.endswith("XMLList"))
    elif kind == "realListXMLList":
        real_columns(si(parent, kind), "SIDF")
    elif kind == "realInterval":
        interval = si(parent, kind)
        si(interval, "valueLowerBoundIncluded", "0.000")
        si(interval, "valueUpperBoundExcluded", "5.000")
        si(interval, "unit", r"\volt")
    elif kind == "hybrid":
        group = si(parent, kind)
        real(si(group, "real"))
        real(si(group, "real"), "1200.0", r"\milli\volt")
    else:
        real(si(parent, kind))


def instrument_cases():
    for kind in ("noQuantity", "constant", "complex", "complexListXMLList", "realListXMLList", "hybrid"):
        doc = certificate()
        group = add(find(doc, "item"), "itemQuantities")
        row = refs(named(group, "itemQuantity", "Nameplate value"), "rating")
        row.set("index", "0")
        text(row, "description", "Input range")
        primitive(row, kind)
        yield "instrument-" + kind, doc


def data_cases():
    doc = certificate()
    content = refs(named(find(doc, "data"), "text", "Supporting information"), "note")
    add(content, "content", "Signal & offset")
    refs(attachment(content, "file"), "raw-file")
    add(add(content, "formula"), "latex", "y = x")
    add(content, "content", "End of record")
    yield "rich-content", doc

    doc = certificate()
    wrapper = refs(add(find(doc, "data"), "xml"), "source")
    # xmlType has a strict ##other wildcard. Only imported globals are available offline.
    real(si(wrapper, "real"))
    yield "custom-xml", doc

    doc = certificate()
    refs(add(find(doc, "data"), "xml"), "source")
    yield "empty-xml", doc

    doc = certificate()
    formula = add(find(doc, "data"), "formula")
    # The optional child is absent. MathML is not imported by the pinned schema.
    refs(add(formula, "mathml"), "math")
    yield "empty-mathml", doc

    doc = certificate()
    formula = refs(add(find(doc, "data"), "formula"), "identity")
    add(formula, "latex", "y = x")
    variable = refs(named(add(formula, "variables"), "variable", "x"), "input")
    text(variable, "description", "Measured voltage")
    add(add(variable, "inputQuantityRefList"), "ref").set("refId", "reading")
    find(doc, "quantity").set("id", "reading")
    for parent, key in ((variable, "domain"), (formula, "codomain")):
        group = refs(add(parent, key), key)
        primitive(refs(add(group, "primitiveQuantity"), key + "-value"), "realInterval")
    yield "formula-domain", doc

    for kind in ("noQuantity", "charsXMLList", "realInterval"):
        doc = certificate()
        formula = add(find(doc, "data"), "formula")
        add(formula, "latex", "y = f(a)")
        parameters = refs(add(formula, "parameters"), "params")
        entry = refs(named(parameters, "parameter", "a"), "coefficient")
        text(entry, "description", "Range selector")
        primitive(entry, kind)
        yield "parameter-" + kind, doc

    doc = certificate()
    quantity = find(doc, "quantity")
    quantity.remove(quantity[0])
    primitive(quantity, "realListXMLList")
    relative(doc, "0.0200 0.0150", vector=True, legacy=True)
    yield "relative-legacy-columns", doc


def uncertainty(parent, kind):
    group = refs(add(parent, "uncertainties"), "budget")
    row = refs(named(group, "uncertainty", "Voltage uncertainty"), "entry")
    text(row, "description", "Combined uncertainty")
    node = refs(add(row, kind), "model")
    if kind == "formulaUncertainty":
        add(add(node, "formula"), "latex", "u = 0.0100")
        si(node, "coverageFactor", "2")
        si(node, "coverageProbability", "0.95")
    else:
        add(node, "relativeUncertaintyValue", "0.0100")
        si(node, "unitRelativeUncertainty", r"\one")


def equipment(parent):
    group = named(parent, "measuringEquipments", "Reference equipment")
    equipment_class(group, "reference-class")
    text(group, "description", "Voltage standards")
    contact(group, "owner")
    ident = add(add(group, "identifications"), "identification")
    add(ident, "issuer", "manufacturer")
    add(ident, "value", "STD-01")
    device = refs(named(group, "measuringEquipment", "Reference source"), "standard")
    equipment_class(device, "device-class")
    text(device, "description", "Calibrated source")
    row = add(add(device, "measuringEquipmentQuantities"), "measuringEquipmentQuantity")
    real(si(row, "real"))
    software(device, "installedSoftware")


def equipment_class(parent, key):
    group = refs(add(parent, "equipmentClass"), key)
    add(group, "reference", "Laboratory catalogue")
    add(group, "classID", "VDC")


def software(parent, field):
    node = named(add(parent, field), "software", "Acquisition")
    add(node, "release", "2.0")


def context(parent):
    group = refs(add(parent, "measurands"), "channels")
    m = refs(named(group, "measurand", "DC voltage"), "voltage")
    text(m, "description", "Output voltage")
    sources = refs(add(m, "informationSources"), "sources")
    source = refs(add(sources, "informationSource"), "manual")
    add(source, "reference", "Service manual")
    specs = refs(add(m, "measurandSpecifications"), "specs")
    spec = refs(named(specs, "measurandSpecification", "Input range"), "range")
    text(spec, "description", "Low range")
    method = refs(named(add(parent, "usedMethods"), "usedMethod", "Direct comparison"), "method")
    text(method, "description", "Compare with reference source")
    add(method, "reference", "WI-1")
    add(method, "link", LINK + "method")
    software(parent, "usedSoftware")
    equipment(parent)
    condition = refs(named(add(parent, "influenceConditions"), "influenceCondition", "Temperature"), "ambient")
    text(condition, "description", "Room temperature")
    report(condition, "certificate")
    named(add(parent, "measurementMetaData"), "metaData", "Acquisition settings")


def measurement_cases():
    for level in ("measurementResults", "measurementResult", "quantity", "list"):
        doc = certificate()
        result = refs(find(doc, "measurementResult"), "measurement")
        result[0].addnext(text(result, "description", "DC calibration"))
        reading = refs(find(doc, "result"), "result")
        reading[0].addnext(text(reading, "description", "Measured voltage"))
        data = find(doc, "data")
        if level == "list":
            group = add(data, "list")
            group.append(find(doc, "quantity"))
            context(group)
            uncertainty(group, "relativeUncertainty")
        elif level == "measurementResults":
            group = find(doc, level)
            context(group)
            group.append(result)
        elif level == "measurementResult":
            context(result)
            result.find(DCC + "measurementMetaData").addprevious(find(result, "results"))
        else:
            context(find(doc, level))
        yield "context-" + level, doc

    for kind in ("relativeUncertainty", "formulaUncertainty"):
        doc = certificate()
        uncertainty(find(doc, "data"), kind)
        yield "data-" + kind, doc


def fixtures():
    yield from admin_cases()
    yield from instrument_cases()
    yield from data_cases()
    yield from measurement_cases()


def invalid_cases():
    """Each mutation changes exactly one field of a positive case."""
    originals = dict(fixtures())
    for name, case, field, operation in (
        ("duplicate-id", "localized-references", "reportTitle", "@id"),
        ("bad-idrefs", "localized-references", "reportTitle", "@refId"),
        ("blank-types", "localized-references", "content", "@refType"),
        ("amendment-id", "amendment-and-vocabulary", "replacedUniqueIdentifier", "remove"),
        ("vocabulary-namespace", "amendment-and-vocabulary", "namespace", "remove"),
        ("owner-location", "owners-and-manufacturer", "owner/location", "remove"),
        ("coordinate-system", "location-and-signatory", "positionCoordinateSystem", "remove"),
        ("coordinate-axis", "location-and-signatory", "positionCoordinate2", "remove"),
        ("duplicate-seal", "location-and-signatory", "cryptElectronicSeal", "repeat"),
        ("authority-location", "statement-authority", "respAuthority/location", "remove"),
        ("instrument-choice", "instrument-constant", "itemQuantity/si:constant", "repeat"),
        ("attachment-name", "rich-content", "fileName", "remove"),
        ("attachment-type", "rich-content", "mimeType", "remove"),
        ("foreign-undeclared", "empty-xml", "xml", "foreign"),
        ("mathml-undeclared", "empty-mathml", "mathml", "math"),
        ("xml-cardinality", "custom-xml", "xml/si:real", "repeat"),
        ("parameter-empty", "parameter-realInterval", "parameter/si:realInterval", "remove"),
        ("domain-empty", "formula-domain", "domain/primitiveQuantity", "remove"),
        ("codomain-empty", "formula-domain", "codomain/primitiveQuantity", "remove"),
        ("variable-domain", "formula-domain", "domain", "remove"),
        ("legacy-columns-empty", "relative-legacy-columns", "relativeUncertaintyXmlList", "remove"),
        ("equipment-class", "context-list", "classID", "remove"),
        ("equipment-quantity", "context-quantity", "measuringEquipmentQuantity", "remove"),
        ("source-reference", "context-measurementResults", "informationSource/reference", "remove"),
        ("method-name", "context-measurementResult", "usedMethod/name", "remove"),
        ("formula-model", "data-formulaUncertainty", "formulaUncertainty/formula", "remove"),
        ("relative-unit", "data-relativeUncertainty", "relativeUncertainty/si:unitRelativeUncertainty", "remove"),
    ):
        doc = deepcopy(originals[case])
        path = "/".join(part if ":" in part else "dcc:" + part for part in field.split("/"))
        node = doc.find(".//" + path, {"dcc": DCC[1:-1], "si": SI[1:-1]})
        if operation == "remove":
            node.getparent().remove(node)
        elif operation == "repeat":
            node.addnext(deepcopy(node))
        elif operation == "foreign":
            ET.SubElement(node, "{urn:example:dcc:readout}readout")
        elif operation == "math":
            ET.SubElement(node, "{http://www.w3.org/1998/Math/MathML}math")
        else:
            node.set(operation[1:], {"@id": "meter", "@refId": "meter 1bad", "@refType": " "}[operation])
        yield "dcc-" + name, doc
