"""Audit the oracle and the independence of the GUM conformance comparisons."""
import unittest
from copy import deepcopy
from decimal import Decimal

from suite.metrology.domain_checks import gum_matches
from vectors.gum import vectors


class GumTests(unittest.TestCase):
    def test_inventory(self):
        def collect(extended):
            rows = list(vectors(extended))
            found = {key: (request, expected) for key, request, expected in rows}
            self.assertEqual(len(rows), len(found))
            return found

        ci, nightly = collect(False), collect(True)
        self.assertEqual((len(ci), len(nightly)), (34, 60))
        for key, row in ci.items():
            self.assertEqual(row, nightly[key])
        self.assertEqual(sum("rejected" in result for _, result in ci.values()), 17)
        for group, count in [(ci, 7), (nightly, 33)]:
            self.assertEqual(sum("outputs" in result and "covariance" in request
                                 for request, result in group.values()), count)

    def test_power_and_resistance_use_the_same_physical_inputs(self):
        expected = {key: result for key, _, result in vectors()}
        self.assertEqual(expected["voltage-current"], expected["voltage-current-cov"])
        self.assertEqual(expected["voltage-current"], expected["milliampere"])
        # Var(P) = 4 * .01 + 144 * .0004 + 48 * (-.0005)
        # Var(R) = .25 * .01 + 9 * .0004 - 3 * (-.0005)
        self.assertEqual(expected["voltage-current"]["covariance"],
                         [["0.0736", "-0.0044"], ["-0.0044", "0.0076"]])

    def test_comparison_detects_loss_of_precision_or_correlation(self):
        expected = {key: result for key, _, result in vectors()}
        for key in ("exact-cancellation", "voltage-current", "near-perfect", "perfect"):
            target = expected[key]
            self.assertTrue(gum_matches(target, target))
            for field in ("standard", "expanded", "jointStandard", "jointExpanded", "variance", "k"):
                modified = deepcopy(target)
                modified["outputs"][0][field] = "0"
                self.assertFalse(gum_matches(modified, target), (key, field))
        target = expected["voltage-current"]
        modified = deepcopy(target)
        modified["covariance"][0][1] = str(-Decimal(modified["covariance"][0][1]))
        self.assertFalse(gum_matches(modified, target))
        self.assertFalse(gum_matches({"rejected": 1}, {"rejected": True}))
        self.assertEqual(expected["perfect"]["outputs"][1]["standard"], "0")
        self.assertEqual(expected["opposite"]["outputs"][0]["standard"], "0")
