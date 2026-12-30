"""Audit the JCGM 106 corpus and independent reference probabilities."""
import unittest
from decimal import Decimal as D

from suite.metrology.conformity_checks import agrees
from vectors.conformity import reference, vectors


class ConformityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = {k: reference(r) for k, r, bad in vectors(True) if not bad}

    def test_inventory(self):
        ci, nightly = list(vectors()), list(vectors(True))
        self.assertEqual((len(ci), len(nightly)), (63, 96))
        self.assertEqual(len({k for k, _, _ in nightly}), len(nightly))
        self.assertEqual(sum(bad for _, _, bad in ci), 16)
        self.assertEqual(sum(bool(r.get("capture")) for _, r, _ in ci), 14)
        for case in ci:
            self.assertIn(case, nightly)

    def test_published_examples(self):
        for name, percent in [("diode", 92), ("vessel", 99), ("oil", 66)]:
            actual = self.cases[name + "-standard"]
            self.assertEqual(round(D(actual["pc"]) * 100), percent)
            self.assertEqual(actual, self.cases[name + "-expanded"])
        process = self.cases["process-resistor"]
        for field, percent in [("pc", 90), ("consumer", 1), ("producer", 7)]:
            self.assertEqual(round(D(process[field])*100), percent)
        # The illustrative 84 items in the text sum previously rounded counts.
        # The marginal measurement law N(1500, 0.12^2 + 0.04^2) gives 84.527... %.
        self.assertEqual(D(process["pa"]), D(".845271076514621501"))

    def test_decision_is_distinct_from_conformance(self):
        simple, guarded = self.cases["mpe-0"], self.cases["mpe-1"]
        self.assertEqual(simple["pc"], guarded["pc"])
        self.assertTrue(simple["accepted"])
        self.assertFalse(guarded["accepted"])
        self.assertIsNone(simple["producer"])
        self.assertIsNone(guarded["consumer"])
        self.assertEqual(D(simple["consumer"]) + D(guarded["producer"]), 1)
        self.assertEqual(self.cases["coverage-touch"]["high"], "1")
        self.assertEqual(self.cases["coverage-outside"]["high"], "0.05")
        self.assertEqual(self.cases["capability"]["cm"], "5")

    def test_global_probability_conservation(self):
        for key, result in self.cases.items():
            if "pa" not in result:
                continue
            pc, pa, rc, rp = (D(result[k]) for k in ("pc", "pa", "consumer", "producer"))
            self.assertLessEqual(abs((pc - rp) - (pa - rc)), D("1e-15"), key)
            self.assertTrue(0 <= rc <= pa and 0 <= rp <= pc, key)
        self.assertEqual(D(self.cases["process-quadrants"]["producer"]), D(".125"))
        self.assertEqual(D(self.cases["process-precise"]["consumer"]), D(".000000000015915494"))
        self.assertEqual(D(self.cases["pairs"]["consumer"]), D(".2"))

    def test_tail_and_monotonicity(self):
        p = [D(self.cases[f"tail-{i}"]["pc"]) for i in range(-12, 13)]
        self.assertEqual(p, sorted(p, reverse=True))
        self.assertEqual(p[-2], D("2e-28"))
        for a, b in zip(p, reversed(p)):
            self.assertEqual(a+b, 1)
        rows = [self.cases[f"guard-{i}"] for i in range(6)]
        for a, b in zip(rows, rows[1:]):
            self.assertGreaterEqual(D(a["consumer"]), D(b["consumer"]))
            self.assertLessEqual(D(a["producer"]), D(b["producer"]))

    def test_comparison_rejects_missing_or_inapplicable_risks(self):
        row = self.cases["diode-standard"]
        self.assertFalse(agrees(dict(row, producer="0"), row, "standard"))
        global_row = self.cases["process-resistor"]
        self.assertFalse(agrees(dict(global_row, pc="NaN"), global_row, "global"))
        self.assertFalse(agrees(dict(global_row, consumer="0.01"), global_row, "global"))
