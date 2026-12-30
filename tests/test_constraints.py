"""Independent witnesses for the DCC 3.4.0-rc.4 constraint matrix."""
from collections import Counter
from itertools import chain, product
import unittest

from lxml import etree as ET

from suite import cli as conformance
from suite.schema import constraint_suite
from suite.schema import path_suite
from vectors import DCC, SI
from vectors.xsd_constraints import Examples, facets
from vectors.xsd_structure import structures
from suite.schema.xsd_paths import XS, Schema


class ConstraintTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.validator = conformance.validator()
        cls.samples = Examples(Schema(conformance.PTB, conformance.NET), path_suite.sources({}))
        cls.rows = list(chain(facets(cls.samples), structures(cls.samples)))
        cls.cases = {t.key: t for t in cls.rows}

    def test_inventory(self):
        facets_seen, choices = constraint_suite.inventory(self.samples, self.cases)
        self.assertEqual(len(self.rows), len(self.cases))
        self.assertEqual(Counter(t["facet"] for t in facets_seen),
                         dict(pattern=20, enumeration=31, minLength=1, minInclusive=1, maxInclusive=1))
        self.assertEqual(Counter(k.split("/")[1].split(":")[0] for k in choices), dict(si=27, dcc=15, ds=6))
        self.assertEqual(Counter(k.split("/")[0] for k in self.cases),
                         dict(facet=193, builtin=72, enum=49, list=86, sequence=1402, choice=750,
                              siblings=94, all=50, repeat=8))
        for label in choices:
            self.assertIn(label + "/empty", self.cases)
            self.assertTrue(self.cases[label + "/branch-0"].valid)
        with self.assertRaisesRegex(ValueError, "No probes"):
            constraint_suite.inventory(self.samples, {k: v for k, v in self.cases.items() if k != "enum/dcc:issuer/owner"})

    def test_reference_verdicts(self):
        expected = {}
        for row in self.rows:
            if row.xml in expected:
                self.assertEqual(row.valid, expected[row.xml], row.key)
                continue
            root = ET.fromstring(row.xml.encode())
            self.assertEqual(root.tag, DCC + "digitalCalibrationCertificate")
            result = self.validator.validate_tree(root)
            self.assertEqual(result.is_valid, row.valid, (row.key, result.errors))
            expected[row.xml] = row.valid
        self.assertEqual((len(expected), sum(expected.values())), (2580, 1146))

    def test_correlation_union_limits(self):
        probes = {}
        for k, row in self.cases.items():
            if k.startswith("facet/si:valueCorrelationXMLListType/"):
                token = ET.fromstring(row.xml.encode()).findtext(".//" + SI + "valueCorrelation")
                probes[token] = row.valid
        for token in ("-1", "1", "NaN", "1E-1"):
            self.assertTrue(probes[token])
        for token in ("-1.0000000000000002", "1.0000000000000002", "nan", "INF", "-INF"):
            self.assertFalse(probes[token])

    def test_no_whitespace_item_in_isolation(self):
        # Inside DCC, list splitting consumes whitespace before item validation.
        # Test the original scalar restriction on its own as well.
        root = ET.Element(XS + "schema", nsmap={"xs": XS[1:-1]})
        decl = self.samples.schema.declarations[XS + "simpleType", "dcc:noWhitespaceStringType"]
        root.append(ET.fromstring(ET.tostring(decl)))
        ET.SubElement(root, XS + "element", name="item", type="noWhitespaceStringType")
        schema = ET.XMLSchema(root)
        item = ET.Element("item")
        for value in ("A", "A-B", "", "a b", "a\tb"):
            item.text = value
            self.assertEqual(schema.validate(item), value in ("A", "A-B"))

    def test_choice_combinations(self):
        for state, suffix in (("realIntervalType", ""), ("realIntervalXMLListType", "XMLList")):
            pairs = set()
            for k, row in self.cases.items():
                if k.startswith(f"siblings/si:{state}/"):
                    self.assertTrue(row.valid)
                    root = ET.fromstring(row.xml.encode())
                    pairs.update((lower, upper) for lower, upper in product(("Included", "Excluded"), repeat=2)
                                 if root.find(f".//{SI}valueLowerBound{lower}{suffix}") is not None
                                 and root.find(f".//{SI}valueUpperBound{upper}{suffix}") is not None)
            self.assertEqual(pairs, set(product(("Included", "Excluded"), repeat=2)))
        for key in ("choice/si:hybridType/0/twice-0", "choice/dcc:dataType/0/pair-0-1",
                    "choice/ds:X509DataType/0/pair-0-1", "choice/dcc:quantityType/1/empty",
                    "all/dcc:administrativeDataType/reverse"):
            self.assertTrue(self.cases[key].valid)
        for key in ("choice/si:hybridType/0/pair-0-1", "choice/dcc:quantityType/0/empty",
                    "sequence/si:realQuantityType/swap-3-4", "sequence/si:realQuantityType/field-5/mixed",
                    "all/dcc:administrativeDataType/field-2/two"):
            self.assertFalse(self.cases[key].valid)
