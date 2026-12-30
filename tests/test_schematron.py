"""Audit rule mappings, XML fixtures and actual SVRL independently of the adapters."""
from collections import Counter
from fractions import Fraction
from functools import cache
from itertools import combinations
import unittest

from lxml import etree as ET

from suite.cli import validator
from suite.schema.schematron_suite import (ALIASES, EXTRA, METROLOGY, PROFILE, PTB, SCH, Profile,
                              UnknownCase, exercise, matches, rules)
from vectors import SI
from vectors.schematron import cases, complete, find, relative, scalar
from vectors.schematron_metrology import covariance, metrology_cases, psd_matrices


def principal_minors(columns):
    """Independent oracle via exact Laplace expansion on the small test matrices."""
    a = [list(map(Fraction, col.split())) for col in columns]
    assert a == [list(row) for row in zip(*a, strict=True)]

    @cache
    def determinant(rows, cols):
        if not rows:
            return Fraction(1)
        return sum((-1)**i * a[rows[0]][col] * determinant(rows[1:], cols[:i] + cols[i+1:])
                   for i, col in enumerate(cols) if a[rows[0]][col])

    for size in range(1, len(a) + 1):
        for indices in combinations(range(len(a)), size):
            yield size, determinant(indices, indices)


class SchematronTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.xsd = validator()
        cls.local = Profile(PROFILE)
        cls.upstream = Profile(PTB, upstream=True)

    def test_inventory_matches_source_in_document_order(self):
        tree = ET.parse(str(PTB))
        self.assertEqual(len(tree.findall(".//" + SCH + "pattern")), 14)
        self.assertEqual(len(tree.findall(".//" + SCH + "rule")), 47)
        nodes = rules(PTB)
        self.assertEqual(Counter(node.get("role") for node in nodes),
                         {"error": 41, "warning": 6, "information": 12})
        inventory = PROFILE.with_name("INVENTORY.md").read_text("utf8")
        rows = [[field.strip() for field in line.split("|")[1:5]]
                for line in inventory.splitlines() if line.startswith("| PTB-")]
        self.assertEqual(rows, [[f"PTB-{index:02}", str(node.sourceline), node.get("role"), code]
                                for index, (node, code) in enumerate(zip(nodes, ALIASES, strict=True), 1)])
        self.assertEqual({node.get("id") for node in rules(PROFILE)}, set(ALIASES) | EXTRA)

    def test_metrology_inventory_and_independent_expectations(self):
        inventory = PROFILE.with_name("INVENTORY.md").read_text("utf8")
        documented = [tuple(field.strip() for field in line.split("|")[1:3])
                      for line in inventory.split("## Metrological rules")[1].split("## Coverage boundaries")[0].splitlines()
                      if line.startswith("| ") and line.split("|")[2].strip() in {"warning", "error"}]
        actual = [(node.get("id"), node.get("role")) for node in rules(PROFILE) if node.get("id") in METROLOGY]
        self.assertCountEqual(documented, actual)
        self.assertEqual(Counter(role for _, role in actual), {"error": 29, "warning": 6})
        rows = list(metrology_cases())
        self.assertEqual(len(rows), 350)
        self.assertEqual({code for row in rows for code in row.local if code in METROLOGY}, METROLOGY)

    def test_covariance_checks_later_coordinates_and_respects_units(self):
        # The first row and column are independent. Only the last pair can fail.
        doc = covariance(True, ("1 0 0", "0 4 7", "0 7 9"))
        series = doc.find(".//" + SI + "realListXMLList")
        series.find(SI + "valueXMLList").text = "1 2 3"
        matrix = series.find(".//" + SI + "covarianceMatrixXMLList")

        def issues():
            self.assertTrue(self.xsd.validate_tree(doc).is_valid)
            return [f["id"] for f in self.local.evaluate(ET.tostring(doc, encoding="unicode"))
                    if f["role"] != "information"]

        self.assertEqual(issues(), ["COV-BOUND"])
        matrix[2][0].find(SI + "valueXMLList").text = "0 6 9"
        self.assertCountEqual(issues(), ["COV-SYMMETRY", "COV-BOUND"])
        matrix[1][0].find(SI + "unitXMLList").text = r"\volt\tothe{2} \volt\tothe{2} \milli\volt\tothe{2}"
        self.assertEqual(issues(), ["COV-PSD-UNKNOWN"])

    def test_covariance_expectations_against_all_principal_minors(self):
        for key, columns, valid in psd_matrices():
            with self.subTest(case=key):
                minors = list(principal_minors(columns))
                self.assertEqual(len(minors), 2**len(columns) - 1)
                self.assertTrue(all(value >= 0 for size, value in minors if size <= 2))
                self.assertEqual(all(value >= 0 for _, value in minors), valid)

    def test_distinct_inputs_and_expected_version_warning(self):
        rows = list(cases())
        self.assertEqual(len(rows), 608)
        self.assertEqual(sum(row.model for row in rows), 146)
        rejected = [row for row in rows if row.ts_rejects_interval]
        self.assertEqual(len(rejected), 7)
        self.assertTrue(all(row.model and {"RANGE-ORDER", "RANGE-EMPTY"}.intersection(row.local) for row in rejected))
        self.assertEqual(len({row.key for row in rows}), len(rows))
        self.assertEqual(len({ET.tostring(row.document) for row in rows}), len(rows))
        for row in rows:
            with self.subTest(case=row.key):
                self.assertEqual(row.document.get("schemaVersion"), "3.4.0-rc.4")
                self.assertEqual(row.upstream.count("VERSION"), 1)
                self.assertNotIn("VERSION", row.local)
                self.assertTrue(self.xsd.validate_tree(row.document).is_valid)

    def test_missing_version_outside_valid_matrix(self):
        doc = complete()
        del doc.attrib["schemaVersion"]
        self.assertFalse(self.xsd.validate_tree(doc).is_valid)
        findings = self.local.evaluate(ET.tostring(doc, encoding="unicode"))
        self.assertEqual([(f["id"], f["role"]) for f in findings if f["role"] != "information"],
                         [("VERSION", "error")])

    def test_reference_location_with_alternate_prefixes(self):
        for prefix in ("certificate", None):
            doc = complete()
            find(doc, "quantity").set("refId", "meter unknown")
            root = ET.Element(doc.tag, doc.attrib, nsmap={prefix: doc.nsmap["dcc"], "units": doc.nsmap["si"]})
            root.extend(list(doc))
            xml = ET.tostring(root, encoding="unicode")
            self.assertTrue(self.xsd.validate_tree(root).is_valid)
            self.assertNotIn("REF-UNKNOWN", [f["id"] for f in self.upstream.evaluate(xml)])
            errors = [f for f in self.local.evaluate(xml) if f["role"] == "error"]
            self.assertEqual([f["id"] for f in errors], ["REF-UNKNOWN"])
            self.assertTrue(errors[0]["location"].endswith("quantity[1]/@Q{}refId"))

    def test_sign_survives_exponents_and_signed_zero(self):
        for value, negative in (("-0.00E5", False), ("-1e-500", True), ("1e-1", False), ("NaN", False)):
            with self.subTest(value=value):
                doc = relative(scalar(), value)
                self.assertTrue(self.xsd.validate_tree(doc).is_valid)
                findings = self.local.evaluate(ET.tostring(doc, encoding="unicode"))
                self.assertEqual("REL-SIGN" in {f["id"] for f in findings}, negative)

    def test_native_comparison_preserves_locations_messages_multiplicity_and_severity(self):
        findings = self.local.evaluate(ET.tostring(complete(), encoding="unicode"))
        self.assertTrue(matches(findings, dict(isValid=True, findings=findings[::-1])))
        self.assertFalse(matches(findings, dict(isValid=False, findings=findings)))
        self.assertFalse(matches(findings, dict(isValid=True, findings=findings + findings[:1])))
        self.assertFalse(matches(findings, {"error": "parse failed"}))
        for field in ("id", "location", "message", "role"):
            altered = [{**findings[0], field: "changed"}, *findings[1:]]
            self.assertFalse(matches(findings, dict(isValid=True, findings=altered)))

    def test_unknown_replay_id_is_rejected(self):
        with self.assertRaises(UnknownCase):
            exercise(self.fail, self.fail, self.xsd, case_id="does-not-exist")
