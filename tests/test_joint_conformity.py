"""Audit the joint conformity oracle, including probabilities with known limits."""
import unittest
from decimal import Decimal as D

from vectors.joint_conformity import DISK, LINE, inside, vectors


class JointConformityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = list(vectors(True))
        cls.expected = {k: target for k, _, target in cls.rows}

    def test_inventory(self):
        self.assertEqual(len(self.rows), len(self.expected))
        for rows, total, certificates in [(list(vectors()), 55, 6), (self.rows, 66, 9)]:
            self.assertEqual(len(rows), total)
            self.assertEqual(sum(bool(r.get("capture")) for k, r, e in rows), certificates)
            self.assertEqual(sum(bool(e.get("rejected")) for k, r, e in rows), 16)
            for k, _, e in rows:
                self.assertEqual(e, self.expected[k])

    def test_pairing_changes_joint_probability(self):
        self.assertEqual(self.expected["joint-paired"]["pc"], "0.5")
        self.assertEqual(self.expected["joint-permuted"]["pc"], "0")
        threshold = self.expected["joint-threshold"]
        self.assertEqual(threshold["hits"], 2)
        self.assertFalse(threshold["meets"])

    def test_normal_correlation_and_covariance_agree(self):
        self.assertEqual(self.expected["joint-zero-scale"]["pc"], "1")
        for i in range(6):
            self.assertEqual(self.expected[f"joint-normal-{i}"], self.expected[f"joint-correlated-{i}"])
        self.assertEqual(self.expected["joint-normal-2"]["hits"], 0)
        self.assertLess(abs(D(self.expected["joint-normal-1"]["pc"]) - D(".5")), D(".08"))
        self.assertLess(abs(D(self.expected["joint-normal-0"]["pc"]) - D(".25")), D(".08"))
        # For two independent standard normals, squared radius is chi-squared with two degrees of freedom.
        analytic = 1 - D("-.5").exp()
        self.assertLess(abs(D(self.expected["joint-large-sample"]["pc"]) - analytic), D(".02"))

    def test_singular_support_and_boundary(self):
        self.assertTrue(inside(LINE, ["1", "-1"]))
        self.assertFalse(inside(LINE, ["0", "1e-28"]))
        self.assertTrue(inside(DISK, [".6", ".8"]))
        self.assertFalse(inside(DISK, [".6", ".8000000000000000000000000001"]))
        for i in range(3):
            self.assertEqual(self.expected[f"joint-translated-{i}"]["hits"], 1)

    def test_risk_denominator_and_conservation(self):
        self.assertEqual(self.expected["joint-risks"], dict(pc="0.6", pa="0.4", consumer="0.2", producer="0.4"))
        for k in ("joint-risks", "joint-bias", "joint-large-process"):
            row = self.expected[k]
            self.assertEqual(D(row["pc"]) - D(row["producer"]), D(row["pa"]) - D(row["consumer"]))

    def test_joint_statement_is_distinct_from_axis_statements(self):
        row = self.expected["joint-corner"]
        self.assertEqual(row["statuses"], ["fail"])
        self.assertEqual(row["individual"], ["pass", "pass"])
        for mutation in ("individual", "aggregate", "value", "order", "rule", "axis-rule", "axis-reference"):
            row = self.expected["joint-changed-" + mutation]
            self.assertTrue(row["valid"])
            self.assertFalse(row["consistent"])
