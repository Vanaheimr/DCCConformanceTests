"""Audit the ILAC-G8 oracle independently of the libraries."""
import unittest

from lxml import etree as ET

from suite.metrology.decision_checks import inspect
from vectors import DCC
from vectors.decisions import case, vectors


class DecisionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.expected = {k: e for k, _, e in vectors(True)}

    def test_inventory(self):
        for extended, count, issued in ((False, 35, 17), (True, 53, 34)):
            rows = list(vectors(extended))
            self.assertEqual(len(rows), count)
            self.assertEqual(len({k for k, _, _ in rows}), count)
            self.assertEqual(sum(r["capture"] and not e.get("rejected") for _, r, e in rows), issued)
            for k, _, e in rows:
                self.assertEqual(e, self.expected[k])

    def test_guard_edges(self):
        self.assertEqual(self.expected["nonBinary"]["statuses"],
                         ["pass", "conditionalPass", "conditionalPass", "conditionalPass",
                          "conditionalFail", "conditionalFail", "fail"])
        self.assertEqual(self.expected["lower"]["statuses"],
                         ["fail", "conditionalFail", "conditionalFail", "conditionalPass", "conditionalPass", "pass"])
        self.assertEqual(self.expected["zero-upper"]["statuses"],
                         ["conditionalFail", "conditionalPass", "pass", "pass", "fail"])
        self.assertEqual(self.expected["expanded"]["statuses"], ["pass", "conditionalPass", "fail", "conditionalFail"])
        self.assertEqual(self.expected["guarded-rejection"]["statuses"], ["pass", "pass", "fail"])
        self.assertEqual(self.expected["binary"]["statuses"], ["pass", "pass"] + ["fail"] * 5)
        self.assertEqual(self.expected["passOnly"]["statuses"], ["pass", "pass"] + ["noPass"] * 5)
        self.assertEqual(self.expected["failOnly"]["statuses"], ["noFail", "noFail"] + ["fail"] * 5)

    def test_semantics_and_syntax_are_checked_separately(self):
        for key in ("reading", "uncertainty", "status", "shape", "references", "convention", "order", "count"):
            target = self.expected["changed-" + key]
            self.assertTrue(target["valid"])
            self.assertFalse(target["consistent"])
            self.assertFalse(target["errors"])
        self.assertTrue(self.expected["changed-spacing"]["consistent"])
        self.assertEqual(self.expected["changed-spacing"]["errors"], ["SPACE-STATUS"])
        self.assertEqual(self.expected["changed-unknown"]["errors"], ["REF-UNKNOWN"])

    def test_issuing_statements_preserves_the_whole_draft(self):
        class Schema:
            def validate_tree(self, _):
                return type("Verdict", (), {"is_valid": True})()

        _, original, expected = case("source", ["0.80"], guard=".2")
        _, issued, _ = case("issued", ["0.80"], guard=".2", mutation="spacing")
        self.assertTrue(inspect(issued["xml"], original, expected, Schema()))
        self.assertFalse(inspect(issued["xml"].replace("0.80", "0.8"), original, expected, Schema()))
        doc = ET.fromstring(issued["xml"].encode())
        doc.find(".//" + DCC + "uniqueIdentifier").text = "a-different-certificate"
        self.assertFalse(inspect(ET.tostring(doc, encoding="unicode"), original, expected, Schema()))
