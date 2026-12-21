"""Audit section 8 tolerances and the independent adaptive reference."""
import unittest
from decimal import Decimal as D

from vectors.monte_carlo import reference as simulate
from vectors.validation import reference, vectors


class ValidationTests(unittest.TestCase):
    def setUp(self):
        self.cases = {key: request for key, request, invalid in vectors() if not invalid}

    def test_inventory(self):
        ci, nightly = list(vectors()), list(vectors(True))
        self.assertEqual((len(ci), len(nightly)), (29, 34))
        self.assertEqual(len({key for key, _, _ in nightly}), len(nightly))
        self.assertEqual(sum(invalid for _, _, invalid in ci), 10)
        self.assertEqual(sum(bool(r.get("capture")) for _, r, _ in ci), 10)
        for case in ci:
            self.assertIn(case, nightly)

    def test_published_comparisons(self):
        for key, dl, dh in [("table-2", "0", ".01"), ("table-3", ".04", ".03")]:
            result = reference(self.cases[key])["comparison"]
            self.assertEqual((D(result["dl"]), D(result["dh"])), (D(dl), D(dh)))
            self.assertEqual(D(result["delta"]), D(".05"))
            self.assertTrue(result["agree"])

    def test_exact_endpoint_decisions(self):
        for key in ("equal-limit", "tiny", "large-offset", "carry"):
            self.assertTrue(reference(self.cases[key])["comparison"]["agree"], key)
        for key in ("lower-outside", "upper-outside", "constant-miss", "mc-scale"):
            self.assertFalse(reference(self.cases[key])["comparison"]["agree"], key)

    def test_tighter_stop_and_budget(self):
        case = self.cases["budget"]
        self.assertTrue(simulate(case)[0]["converged"])
        v = reference(case)
        self.assertEqual(D(v["mc"]["tolerance"]) * 5, D(v["comparison"]["delta"]))
        self.assertTrue(v["comparison"]["agree"])
        self.assertFalse(v["validated"])
        self.assertEqual(v["status"], "inconclusive")
        for key, batches in [("at-stop", 2), ("stabilizes", 4)]:
            v = reference(self.cases[key])
            self.assertTrue(v["validated"])
            self.assertEqual(v["mc"]["batches"], batches)

    def test_linear_and_nonlinear(self):
        self.assertEqual(reference(self.cases["gaussian"])["status"], "validated")
        squared = reference(self.cases["nonlinear"])
        self.assertTrue(squared["mc"]["converged"])
        self.assertEqual(squared["status"], "notValidated")
        self.assertGreater(D(squared["comparison"]["dh"]), D(".8"))
