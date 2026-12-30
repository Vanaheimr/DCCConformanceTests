"""Deterministic XSD boundary tests on complete certificates, independent of both readers."""
from copy import deepcopy
from dataclasses import dataclass

from lxml import etree as ET

from suite.crypto.signatures import DS
from suite.schema.xsd_paths import XS, ROOT, name, ref


@dataclass(frozen=True)
class Case:
    key: str
    valid: bool
    xml: str


def case(key, valid, root):
    return Case(key, valid, ET.tostring(root, encoding="unicode"))


def clone(node):
    """Return a fresh certificate and the same occurrence within that copy."""
    indices = []
    for parent in node.iterancestors():
        indices.append(parent.index(node))
        node = parent
    root = target = deepcopy(node)
    for i in reversed(indices):
        target = target[i]
    return root, target


class Examples:
    """Pick a short, real instance of each reachable field in the path corpus."""

    def __init__(self, schema, documents):
        self.schema = schema
        self.parents = {}
        self.children = {}
        self.values = {}
        # SignatureProperty is inside ds:Object's lax wildcard, beyond the path graph.
        prop = schema.target(schema.declarations[XS + "element", "ds:SignatureProperty"])
        for _, xml in sorted(documents, key=lambda pair: (len(pair[1]), pair[0])):
            doc = ET.fromstring(xml.encode())
            self.visit(schema.nodes["/"][ROOT], doc)
            for node in doc.iter(DS + "SignatureProperty"):
                self.visit(prop, node)

    def visit(self, state, parent):
        self.parents.setdefault(state, parent)
        extension = self.schema.types[state].find(f"{XS}simpleContent/{XS}extension")
        if extension is not None:
            self.values.setdefault(ref(extension, "base"), (parent, None))
        for key, decl in self.schema.fields[state].items():
            if key.startswith("@") and key[1:] in parent.attrib:
                self.index_value(decl, parent, key[1:])
        for child in parent:
            if not isinstance(child.tag, str):
                continue
            edge = name(child.tag)
            if edge not in self.schema.nodes[state]:
                edge = "*"
            self.children.setdefault((state, edge), child)
            target = self.schema.nodes[state][edge]
            if target:
                self.visit(target, child)
            elif edge != "*":
                self.index_value(self.schema.fields[state][edge], child, None)

    def index_value(self, decl, node, attr):
        typ = ref(decl, "type") if decl.get("type") else self.schema.qualified(decl)
        self.values.setdefault(typ, (node, attr))

    def change(self, typ, value):
        node, attr = self.values[typ]
        root, target = clone(node)
        if attr:
            target.set(attr, value)
        else:
            target.text = value
        return root


# Corpus expectations come from the restrictions, never from a reader's verdict.
SIGNED = (("-1", "-0", "+0.0", ".5", "1.", "-2.50E+3", "NaN"), ("", "INF", "-INF", "1,5", "1e", "1 2"))
UNSIGNED = (("0", "+0", ".5", "1.", "2e-6", "NaN"), ("-0", "-1", "INF", "1,5", "1e"))
FACTOR = (("1", "1.", "+1.25", "2", "NaN"), ("0", "0.999", "01", "-1", "1E1", "INF"))
PROBABILITY = (("0", "0.", "+0.001", "0.999999", "1", "1.000", "NaN"),
               ("-0", "-0.001", ".5", "1.000001", "2", "1e-1", "INF"))
CORRELATION = (("-1", "-0.9999999999999999", "0", "0.9999999999999999", "1", "NaN", "1E-1"),
               ("-1.0000000000000002", "1.0000000000000002", "INF", "-INF", "nan", "0 NAN 1"))
BOUNDARIES = {
    "dcc:schemaVersion": (("3.4.0-rc.4",), ("3.4.0", "3.4.0-rc.40", "3x4x0-rcx4", " 3.4.0-rc.4")),
    "dcc:notEmptyStringType": (("A", "A  B", "Δ\t42"), ("", " ", " A", "A ")),
    "dcc:stringISO3166Type": (("AA", "ZZ"), ("A", "AAA", "Az", "00", "ÄÖ")),
    "dcc:stringISO639Type": (("aa", "zz"), ("a", "abc", "En", "12", "äö")),
    "dcc:refTypesType": (("a", " a\tb\nc "), ("", " \t\n")),
    "si:unitRelativeUncertaintyType": ((r"\one", r"\percent", r"\ppm"), ("one", r"\volt", r"\PPM")),
    "si:decimalType": SIGNED,
    "si:valueStandardMUType": UNSIGNED,
    "si:valueExpandedMUType": UNSIGNED,
    "si:valueContributionMUXMLListType": (("0 -1 +2.5e-2 NaN",), ("0 INF 1", "0 1,2")),
    "si:valueCorrelationXMLListType": CORRELATION,
    "si:dofType": (FACTOR[0] + ("INF",), FACTOR[1][:-1] + ("-INF",)),
    "si:intervalMinType": SIGNED,
    "si:intervalMaxType": SIGNED,
    "si:intervalMinExcludedType": SIGNED,
    "si:intervalMaxExcludedType": SIGNED,
    "si:kValueType": FACTOR,
    "si:probabilityValueType": PROBABILITY,
    "si:uniqueIdentifierType": (("A", "Ü-01"), ("", "  ", "A B", "A\tB")),
    "si:uncertaintyValueType": UNSIGNED,
}
BUILTINS = {
    "xs:positiveInteger": (("1", "+2", "01"), ("0", "-1", "1.0")),
    "xs:nonNegativeInteger": (("0", "1", "+10"), ("-1", "1.0", "1e1")),
    "xs:boolean": (("0", "1", "true", "false"), ("2", "TRUE", "yes", "")),
    "xs:date": (("2000-02-29", "2024-12-31", "2024-01-01Z", "2024-01-01-14:00"),
                ("1900-02-29", "2023-02-29", "2024-04-31", "2024-01-01-14:01")),
    "xs:dateTime": (("2024-02-29T23:59:59Z", "2024-01-01T00:00:00+14:00"),
                    ("2024-02-30T12:00:00Z", "2024-01-01T12:60:00", "2024-01-01T12:00:00+14:01",
                     "2024-01-01T12:00:00-15:00")),
    "xs:ID": (("_meter", "meter-1"), ("1meter", "m eter", "meter:1")),
    "xs:duration": (("P1D", "PT0S", "-PT0.5S"), ("P", "PT", "24:00:00")),
    "xs:integer": (("-1", "0", "9007199254740993"), ("1.5", "1e2")),
    "xs:base64Binary": (("AA==", "AAE=", "AAEC", " A A E = "), ("A", "A===", "A!EC")),
    "ds:CryptoBinary": (("AA==", "AQAB"), ("A", "AQ=A")),
    "si:significantDigitType": (("-1", "0", "+1"), ("1.5", "1E2", "NaN")),
    "ds:HMACOutputLengthType": (("0", "1", "128"), ("1.0", "1e2")),
}


def restrictions(schema):
    """Collect named and anonymous simple-type restrictions in all three schemas."""
    for root in {decl.getroottree().getroot() for decl in schema.declarations.values()}:
        for restriction in root.iter(XS + "restriction"):
            owner = restriction.getparent()
            if owner.get("name") is None:
                owner = owner.getparent()
            for item in restriction:
                if isinstance(item.tag, str) and item.get("value") is not None:
                    yield schema.qualified(owner), ET.QName(item).localname, item.get("value")


def facets(samples):
    for typ, kind, value in sorted(restrictions(samples.schema)):
        if kind == "enumeration":
            yield case(f"enum/{typ}/{value}", True, samples.change(typ, value))
    enums = {typ for typ, kind, _ in restrictions(samples.schema) if kind == "enumeration"}
    for typ in sorted(enums):
        for i, bad in enumerate(("", "INVALID", " other ")):
            yield case(f"enum/{typ}/reject-{i}", False, samples.change(typ, bad))

    for category, probes in (("facet", BOUNDARIES), ("builtin", BUILTINS)):
        for typ, groups in probes.items():
            for valid, values in zip((True, False), groups):
                for i, value in enumerate(values):
                    label = "accept" if valid else "reject"
                    yield case(f"{category}/{typ}/{label}-{i}", valid, samples.change(typ, value))

    # List item constraints apply after XML whitespace splitting. Empty lists
    # are legal except for refTypesType, which has an explicit minLength.
    for (tag, typ), decl in sorted(samples.schema.declarations.items()):
        if tag != XS + "simpleType" or (node := decl.find(XS + "list")) is None:
            continue
        item = ref(node, "itemType")
        good, bad = {
            "si:valueCorrelationType": ("-1 0 NaN 1", "1.0000000000000002"),
            "si:valueContributionMUType": ("+1 -1", "INF"),
            "si:distributionParameterType": ("1.00 2E-3", "INF"),
            "dcc:stringConformityStatementStatusType": ("pass fail", "PASS"),
        }.get(item, (None, None))
        groups = BOUNDARIES.get(item) or BUILTINS.get(item)
        if groups:
            good = groups[0][0]
            bad = next((v for v in groups[1] if v and not any(c.isspace() for c in v)), None)
            if item == "si:uniqueIdentifierType":
                bad = None
        if good is None:
            good = "A"
        yield case(f"list/{typ}/empty", True, samples.change(typ, ""))
        yield case(f"list/{typ}/split", True, samples.change(typ, f" {good}\t{good}\n"))
        if bad:
            yield case(f"list/{typ}/middle", False, samples.change(typ, f"{good} {bad} {good}"))
        if item == "xs:dateTime":
            yield case(f"list/{typ}/offset", False, samples.change(typ, f"{good} 2024-02-29T00:00:00-14:01"))
