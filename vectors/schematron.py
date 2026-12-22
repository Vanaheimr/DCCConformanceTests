"""XSD-valid DCC 3.4.0-rc.4 examples with explicit semantic expectations."""
from copy import deepcopy
from dataclasses import dataclass, replace
from itertools import product

from lxml import etree as ET

from vectors import DCC, SI, ROOT

GLOBAL = "METHOD-GLOBAL SOFTWARE-GLOBAL CONDITION-GLOBAL"
FIELDS = (("METHOD", "usedMethods", "usedMethod"),
          ("SOFTWARE", "usedSoftware", "software"),
          ("CONDITION", "influenceConditions", "influenceCondition"))


@dataclass(frozen=True)
class Case:
    key: str
    document: ET._Element
    local: tuple[str, ...]
    upstream: tuple[str, ...]
    model: bool = False
    ts_rejects_interval: bool = False


def case(key, doc, expected="", upstream=None, declarations=GLOBAL):
    """Use the same expectations unless an audited PTB difference is explicit."""
    local = declarations.split() + expected.split()
    raw = declarations.split() + (expected if upstream is None else upstream).split()
    return Case(key, doc, tuple(local), tuple(raw + ["VERSION"]))


def find(node, name):
    return node.find(".//" + DCC + name)


def add(node, name, value=None):
    child = ET.SubElement(node, DCC + name)
    child.text = value
    return child


def remove(node):
    node.getparent().remove(node)


def context(parent, plural, singular):
    group = add(parent, plural)
    item = add(group, singular)
    add(add(item, "name"), "content", "Test")
    if singular == "software":
        add(item, "release", "v2.0")
    if parent.tag in (DCC + "measurementResults", DCC + "measurementResult"):
        boundary = "results" if parent.tag == DCC + "measurementResult" else "measurementResult"
        parent.find(DCC + boundary).addprevious(group)


def base():
    doc = ET.parse(str(ROOT / "certificate.xml")).getroot()
    find(doc, "release").text = "v1.0"
    find(doc, "quantity").set("refId", "meter")
    return doc


def complete():
    doc = base()
    for _, plural, singular in FIELDS:
        context(find(doc, "measurementResult"), plural, singular)
    return doc


def placement():
    # Keep the original six examples, including the missing-software warning.
    for key in ("global", "local", "missing-method", "missing-condition", "both-missing", "bad-release"):
        doc = base()
        expected = ["SOFTWARE-MISSING"]
        if key == "bad-release":
            find(doc, "release").text = "1.0"
            expected.append("RELEASE")
        for code, plural, singular in (FIELDS[0], FIELDS[2]):
            if key in ("missing-" + code.lower(), "both-missing"):
                expected.append(code + "-MISSING")
            else:
                local = key == "local"
                context(find(doc, "quantity" if local else "measurementResult"), plural, singular)
                expected.append(code + ("-LOCAL" if local else "-GLOBAL"))
        yield case(key, doc, declarations=" ".join(expected))

    # Mixed scopes expose accidental inheritance between declarations.
    for locations in product(("shared", "global", "local"), repeat=3):
        doc = base()
        local, raw = [], []
        for (code, plural, singular), scope in zip(FIELDS, locations):
            owner = {"shared": "measurementResults", "global": "measurementResult", "local": "quantity"}[scope]
            context(find(doc, owner), plural, singular)
            local.append(code + ("-LOCAL" if scope == "local" else "-GLOBAL"))
            raw.append(code + "-MISSING" if scope == "shared" else local[-1])
        yield case("scope-" + "-".join(locations), doc, " ".join(local), " ".join(raw), "")

    for index, (code, plural, singular) in enumerate(FIELDS):
        for mode in ("list", "items", "partial", "none", "outer", "inner", "sibling"):
            doc = complete()
            remove(find(doc, plural))
            q = find(doc, "quantity")
            parent = q.getparent()
            listing = add(parent, "list")
            target = add(listing, "list") if mode in ("inner", "outer", "sibling") else listing
            target.append(q)
            other = deepcopy(q)
            target.append(other)
            common = " ".join(v for i, v in enumerate(GLOBAL.split()) if i != index)
            if mode in ("list", "outer", "inner"):
                context(listing if mode == "outer" else target, plural, singular)
                expected = code + "-LIST"
            elif mode == "sibling":
                sibling = add(listing, "list")
                sibling.append(deepcopy(q))
                context(sibling, plural, singular)
                expected = f"{code}-LIST {code}-LIST-MISSING"
            elif mode in ("items", "partial"):
                context(q, plural, singular)
                if mode == "items":
                    context(other, plural, singular)
                expected = code + "-ITEM " + code + ("-ITEM" if mode == "items" else "-LIST-MISSING")
            else:
                expected = code + "-LIST-MISSING"
            raw = expected + " " + code + "-LIST-MISSING" if mode == "outer" else expected
            yield case(f"list-{code.lower()}-{mode}", doc, expected, raw, common)

        doc = complete()
        group = find(doc, "measurementResult")
        second = deepcopy(group)
        group.addnext(second)
        remove(find(second, plural))
        expected = [v for i, v in enumerate(GLOBAL.split()) if i != index]
        yield case(f"group-{code.lower()}-isolated", doc, " ".join(expected + [code + "-MISSING"]))


def administration():
    for key, start, end, expected in [
        ("same", "2024-02-29", "2024-02-29", ""),
        ("leap", "2024-02-28", "2024-02-29", ""),
        ("reverse", "2024-03-01", "2024-02-29", "DATE-ORDER"),
        ("year", "2024-12-31", "2025-01-01", ""),
        ("reverse-year", "2025-01-01", "2024-12-31", "DATE-ORDER"),
        ("utc", "2024-02-29Z", "2024-02-29+00:00", ""),
        ("offset", "2024-02-29-02:00", "2024-02-29+02:00", "DATE-ORDER"),
    ]:
        doc = complete()
        find(doc, "beginPerformanceDate").text = start
        find(doc, "endPerformanceDate").text = end
        yield case("date-" + key, doc, expected)

    for valid, releases in [(True, ["v0", "R 12", "a1.2", "b123.0.99", "Z999.999.999.999"]),
                            (False, ["2024", "v1.", "v.1", "v1.2.3.4.5", "V1000", "v1-beta", "VV1", "a  1"])]:
        for index, text in enumerate(releases):
            doc = complete()
            find(doc, "release").text = text
            yield case(f"release-{'ok' if valid else 'invalid'}-{index}", doc, "" if valid else "RELEASE")

    for code in ("AT", "US", "CH", "JP", "AF", "AL", "AS", "AX", "DZ", "ZZ", "XX"):
        doc = complete()
        find(doc, "countryCodeISO3166_1").text = code
        yield case("country-" + code, doc, "COUNTRY" if code in ("ZZ", "XX") else "",
                   "COUNTRY" if code in ("ZZ", "XX", "AF", "AL", "AS", "AX", "DZ") else "")

    for code in ("ar", "fr", "ja", "bh", "zz", "xx"):
        for field, rule in [("used", "LANG-USED"), ("mandatory", "LANG-MANDATORY")]:
            doc = complete()
            find(doc, field + "LangCodeISO639_1").text = code
            if field == "used":
                find(doc, "content").set("lang", code)
            yield case(f"language-{field}-{code}", doc, rule if code in ("zz", "xx") else "",
                       rule if code in ("zz", "xx", "bh") else "")

    for key, languages, expected, raw in [
        ("both", ("en", "de"), "", None),
        ("missing", ("de",), "LANG-INCOMPLETE", None),
        ("undeclared", ("fr", "en"), "LANG-UNKNOWN LANG-INCOMPLETE", "LANG-UNKNOWN"),
        ("duplicate", ("de", "de"), "LANG-INCOMPLETE LANG-REPEATED", "LANG-REPEATED"),
        ("extra", ("de", "en", "fr"), "LANG-UNKNOWN", "LANG-UNKNOWN LANG-INCOMPLETE"),
        ("repeated", ("de", "en", "en"), "LANG-REPEATED", "LANG-REPEATED LANG-INCOMPLETE"),
        ("implicit", (None,), "LANG-ABSENT", None),
        ("partial", ("de", None), "LANG-INCOMPLETE LANG-ABSENT", None),
    ]:
        doc = complete()
        title = find(doc, "reportTitle")
        title.clear()
        for lang in languages:
            content = add(title, "content", "Test")
            if lang:
                content.set("lang", lang)
        yield case("translation-" + key, doc, expected, raw)
    doc = complete()
    lang = find(doc, "usedLangCodeISO639_1")
    lang.addnext(deepcopy(lang))
    yield case("language-duplicate", doc, "LANG-DUPLICATE", "LANG-DUPLICATE LANG-DUPLICATE LANG-INCOMPLETE")


def references():
    for key, refs, expected, raw in [
        ("unicode", "gerät", "", None), ("multi", "meter second", "", None),
        ("repeated", "meter meter", "", None), ("unused", None, "ID-UNUSED", None),
        ("unknown", "unknown", "ID-UNUSED REF-UNKNOWN", None),
        ("case", "Meter", "ID-UNUSED REF-UNKNOWN", None),
        ("mixed", "meter unknown", "REF-UNKNOWN", ""),
        ("mixed-first", "unknown meter", "REF-UNKNOWN", ""),
        ("mixed-middle", "meter unknown second", "REF-UNKNOWN", ""),
        ("spaces", "meter  second", "SPACE-REFID", None),
        ("tab", "meter\tsecond", "SPACE-REFID", "REF-UNKNOWN ID-UNUSED ID-UNUSED"),
        ("outer", " meter ", "SPACE-REFID", None),
    ]:
        doc = complete()
        if key == "unicode":
            find(doc, "item").set("id", refs)
        if refs and "second" in refs:
            find(doc, "measurementResult").set("id", "second")
        q = find(doc, "quantity")
        if refs:
            q.set("refId", refs)
        else:
            del q.attrib["refId"]
        yield case("ref-" + key, doc, expected, raw)
    for index, refs in enumerate(["dc", "dc voltage", " dc", "dc  voltage", "dc\nvoltage"]):
        doc = complete()
        find(doc, "quantity").set("refType", refs)
        yield case(f"ref-type-{index}", doc, "SPACE-REFTYPE" if index > 1 else "", "" if index == 4 else None)


def si(parent, name, value=None):
    child = ET.SubElement(parent, SI + name)
    child.text = value
    return child


def scalar(value="100", unit=r"\volt", uncertainty=None):
    doc = complete()
    real = doc.find(".//" + SI + "real")
    real.find(SI + "value").text = value
    real.find(SI + "unit").text = unit
    if uncertainty:
        legacy = uncertainty == "legacy"
        mu = si(real, "expandedUnc") if legacy else si(si(real, "measurementUncertaintyUnivariate"), "expandedMU")
        si(mu, "uncertainty" if legacy else "valueExpandedMU", "2")
        si(mu, "coverageFactor", "2")
        si(mu, "coverageProbability", "0.95")
    return doc


def table(units=r"\volt", values="1 2 3", kind=None, magnitudes="0.1"):
    doc = complete()
    q = find(doc, "quantity")
    remove(q[0])
    series = si(q, "realListXMLList")
    si(series, "valueXMLList", values)
    si(series, "unitXMLList", units)
    if kind:
        legacy = kind.startswith("legacy")
        parent = series if legacy else si(series, "measurementUncertaintyUnivariateXMLList")
        container, field = {
            "expanded": ("expandedMUXMLList", "valueExpandedMUXMLList"),
            "standard": ("standardMUXMLList", "valueStandardMUXMLList"),
            "interval": ("coverageIntervalMUXMLList", "valueStandardMUXMLList"),
            "legacy": ("expandedUncXMLList", "uncertaintyXMLList"),
            "legacy-interval": ("coverageIntervalXMLList", "standardUncXMLList"),
        }[kind]
        mu = si(parent, container)
        si(mu, field, magnitudes)
        if "interval" in kind:
            si(mu, "intervalMinXMLList", "0.9 1.9 2.9")
            si(mu, "intervalMaxXMLList", "1.1 2.1 3.1")
        elif kind != "standard":
            si(mu, "coverageFactorXMLList", "2")
        if kind != "standard":
            si(mu, "coverageProbabilityXMLList", "0.95")
        si(mu, "distributionXMLList", "normal")
    return doc


def relative(doc, value, vector=False, legacy=False, unit=r"\one"):
    q = find(doc, "quantity")
    owner = q if legacy else add(add(q, "uncertainties"), "uncertainty")
    rel = add(owner, "relativeUncertainty")
    if legacy:
        item = add(rel, "relativeUncertaintyXmlList" if vector else "relativeUncertaintySingle")
        si(item, "valueXMLList" if vector else "value", value)
        si(item, "unitXMLList" if vector else "unit", unit)
    else:
        suffix = "XMLList" if vector else ""
        add(rel, "relativeUncertaintyValue" + suffix, value)
        si(rel, "unitRelativeUncertainty" + suffix, unit)
    return doc


def uncertainties():
    for kind in ("legacy", "expanded", "standard", "interval", "legacy-interval"):
        for n in (1, 2, 3, 4):
            doc = table(kind=kind, magnitudes=" ".join(["0.1"] * n))
            expected = "" if n in (1, 3) else "MU-COUNT"
            yield case(f"mu-{kind}-{n}", doc, expected, expected if kind == "legacy" else "")
    for field in ("coverageFactor", "coverageProbability", "distribution", "intervalMin", "intervalMax"):
        doc = table(kind="interval" if field.startswith("interval") else "expanded")
        node = doc.find(".//" + SI + field + "XMLList")
        node.text = " ".join(node.text.split()[:1] * 2)
        yield case("mu-length-" + field, doc, "MU-PARAMETERS", "")

    for unit in (r"\one", r"\ppm", r"\percent"):
        for vector in (False, True):
            doc = relative(table() if vector else scalar(), "0.2", vector, unit=unit)
            yield case(f"relative-{unit[1:]}-{int(vector)}", doc)
    for key, doc, expected in [
        ("scalar-on-list", relative(table(), "0.1"), "REL-SCALAR"),
        ("list-on-scalar", relative(scalar(), "0.1", True), "REL-LIST"),
        ("negative", relative(scalar(), "-0.1"), "REL-SIGN"),
        ("negative-row", relative(table(), "0.1 -0.2 0.1", True), "REL-SIGN"),
        ("two-values", relative(table(), "0.1 0.2", True), "REL-COUNT"),
        ("three-values", relative(table(), "0.1 0.2 0.3", True), ""),
        ("two-units", relative(table(), "0.1", True, unit=r"\one \percent"), "REL-PARAMETERS"),
        ("spacing", relative(table(), "0.1  0.2 0.3", True), "SPACE-RELATIVE"),
        ("standalone", relative(scalar("0"), "0"), ""),
        ("missing-legacy", relative(scalar(), "0.02", legacy=True), "REL-BASE"),
        ("wrong-legacy", relative(table(), "0.02", legacy=True), "REL-BASE REL-SCALAR"),
    ]:
        yield case("relative-" + key, doc, expected, "")
    parameters = {"coverageFactor": "2", "coverageProbability": "0.95", "distribution": "normal"}
    for short in (None, *parameters):
        doc = relative(table(), ".1 .2 .3", True)
        rel = find(doc, "relativeUncertainty")
        for field, value in parameters.items():
            si(rel, field + "XMLList", " ".join([value] * (2 if short == field else 3)))
        yield case("relative-parameters-" + (short or "aligned"), doc, "REL-PARAMETERS" if short else "", "")

    for kind in ("legacy", "expanded"):
        for name, value, ratio, unit, expected in [
            ("one", "100", ".02", r"\one", ""),
            ("percent", "-100", "2", r"\percent", ""),
            ("ppm", "100", "20000", r"\ppm", ""),
            ("scientific-percent", "-4E2", "5.0e-1", r"\percent", ""),
            ("scientific-percent-wrong", "-4E2", "5.1e-1", r"\percent", "REL-RATIO"),
            ("scientific-ppm", "8e4", "2.5E1", r"\ppm", ""),
            ("scientific-ppm-wrong", "8e4", "2.4E1", r"\ppm", "REL-RATIO"),
            ("wrong", "100", "0.2", r"\one", "REL-RATIO"),
            ("zero", "0", "0", r"\one", "REL-RATIO"),
            ("nan", "NaN", "NaN", r"\one", ""),
        ]:
            doc = relative(scalar(value, uncertainty=kind), ratio, legacy=True, unit=unit)
            yield case(f"relative-{kind}-{name}", doc, expected, "")
    for key, doc, expected, raw in [
        ("valid", table(kind="legacy"), "", ""),
        ("modern", table(kind="expanded"), "", "REL-LIST-BASE"),
        ("missing", table(), "REL-LIST-BASE", None),
        ("shape", scalar(), "REL-LIST-BASE REL-LIST", None),
    ]:
        yield case("legacy-list-" + key, relative(doc, "0.1", True, True), expected, raw)
    yield case("legacy-list-length", relative(table(kind="legacy"), ".1 .2", True, True), "REL-COUNT")


def units():
    for key, value, expected, raw in [
        ("plain", r"\volt", "", None), ("compound", r"\metre\second\tothe{-1}", "", None),
        ("split", r"\kilo \volt", "UNIT-SCALAR", None), ("empty", "", "UNIT-SCALAR", ""),
        ("newline", "\\kilo\n\\volt", "UNIT-SCALAR", ""),
    ]:
        yield case("unit-" + key, scalar(unit=value), expected, raw)
    for key, value, expected, raw in [
        ("shared", r"\ampere", "", None),
        ("different", r"\volt \ampere \watt", "", "UNIT-REPEATED"),
        ("mixed", r"\volt \volt \ampere", "", "UNIT-REPEATED"),
        ("uniform", r"\volt \volt \volt", "UNIT-REPEATED", None),
        ("short", r"\volt \ampere", "UNIT-COUNT", "UNIT-COUNT UNIT-REPEATED"),
        ("long", r"\volt \ampere \volt \ampere", "UNIT-COUNT", "UNIT-COUNT UNIT-REPEATED"),
        ("short-uniform", r"\volt \volt", "UNIT-COUNT UNIT-REPEATED", None),
        ("double", r"\volt  \ampere \watt", "SPACE-UNITS", "SPACE-UNITS UNIT-COUNT UNIT-REPEATED"),
    ]:
        yield case("units-" + key, table(units=value), expected, raw)
    for key, symbol, definition, use, expected in [
        ("si", None, False, r"\milli\volt", ""),
        ("declared", "|ticks", True, "|ticks", ""),
        ("unknown", None, False, "|ticks", "UNIT-UNDECLARED"),
        ("mismatch", "|other", True, "|ticks", "UNIT-UNDECLARED"),
        ("no-definition", "|ticks", False, "|ticks", "UNIT-DEFINITION"),
        ("no-name", None, True, "|ticks", "UNIT-NAME UNIT-UNDECLARED"),
    ]:
        doc = complete()
        q = find(doc, "quantity")
        hybrid = si(q, "hybrid")
        hybrid.append(q[0])
        real = si(hybrid, "real")
        si(real, "value", "8000")
        si(real, "unit", use)
        if symbol or definition:
            statement = add(add(find(doc, "administrativeData"), "statements"), "statement")
            if definition:
                add(statement, "nonSIDefinition", "Ten ticks per volt")
            if symbol:
                add(statement, "nonSIUnit", symbol)
        yield case("hybrid-" + key, doc, "HYBRID-VALUE" if key == "si" else expected, expected)


def spacing():
    # Keep the same list members. Only their lexical separators change.
    for field, kind, rule, value in [
        ("valueXMLList", None, "VALUES", "1 2 3"),
        ("labelXMLList", None, "LABELS", "a b c"),
        ("dateTimeXMLList", None, "DATES", "2024-01-01T10:00:00 2024-01-02T10:00:00 2024-01-03T10:00:00"),
        ("uncertaintyXMLList", "legacy", "EXPANDED", ".1 .2 .3"),
        ("valueExpandedMUXMLList", "expanded", "EXPANDED", ".1 .2 .3"),
        ("coverageFactorXMLList", "expanded", "FACTOR", "2 2 2"),
        ("coverageProbabilityXMLList", "expanded", "PROBABILITY", "0.95 NaN 0.95"),
        ("distributionXMLList", "expanded", "DISTRIBUTION", "normal normal normal"),
        ("standardUncXMLList", "legacy-interval", "STANDARD", ".1 .2 .3"),
        ("valueStandardMUXMLList", "standard", "STANDARD", ".1 .2 .3"),
        ("intervalMinXMLList", "interval", "MIN", "0.8 1.8 2.8"),
        ("intervalMaxXMLList", "interval", "MAX", "1.2 2.2 3.2"),
    ]:
        for mode in ("canonical", "outer", "tab"):
            doc = table(kind=kind)
            series = doc.find(".//" + SI + "realListXMLList")
            node = series.find(".//" + SI + field)
            if node is None:
                node = si(series, field)
                if field == "labelXMLList":
                    series.insert(0, node)
            node.text = {"canonical": value, "outer": " " + value, "tab": value.replace(" ", "\t")}[mode]
            local = "SPACE-" + rule if mode != "canonical" else ""
            raw = local if mode == "outer" and not field.startswith(("valueStandard", "valueExpanded")) else ""
            if field == "uncertaintyXMLList" and mode == "outer":
                raw += " MU-COUNT"
            yield case(f"space-{field}-{mode}", doc, local, raw)
    for index, separator in enumerate((" ", "  ", "\n")):
        doc = complete()
        q = find(doc, "quantity")
        listing = add(q.getparent(), "list")
        add(listing, "dateTimeXMLList", separator.join(["2024-01-01T00:00:00", "2024-01-02T00:00:00"]))
        listing.append(q)
        listing.append(deepcopy(q))
        yield case(f"space-dcc-date-{index}", doc, "SPACE-DCC-DATES" if index else "", "")
        doc = complete()
        statement = add(add(find(doc, "administrativeData"), "statements"), "statement")
        add(statement, "conformityXMLList", separator.join(["pass", "fail"]))
        yield case(f"space-status-{index}", doc, "SPACE-STATUS" if index else "", "")


def cases():
    # These exercise inheritance across the typed certificate models as well as raw XML.
    for row in placement():
        yield replace(row, model=True)
    yield from administration()
    yield from references()
    yield from uncertainties()
    yield from units()
    yield from spacing()
    from vectors.schematron_metrology import metrology_cases
    yield from metrology_cases()
