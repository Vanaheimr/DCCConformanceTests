"""Audit the independent reference for joint Monte Carlo output vectors."""
import unittest
from decimal import Decimal as D

from suite.metrology.numeric_checks import matches
from vectors.joint import reference, vectors


class JointTests(unittest.TestCase):
    def test_inventory(self):
        def collect(extended):
            rows = list(vectors(extended))
            found = {key: (request, rejected) for key, request, rejected in rows}
            self.assertEqual(len(found), len(rows))
            return found

        ci, nightly = collect(False), collect(True)
        self.assertEqual((len(ci), len(nightly)), (37, 44))
        self.assertEqual(sum(bad for _, bad in ci.values()), 10)
        self.assertEqual(sum("units" in req for req, _ in ci.values()), 10)
        for key in ci:
            self.assertEqual(ci[key], nightly[key])

    def test_shared_input_moments(self):
        # JCGM 102 equation (22). Var(X1) = Var(X2) = 0.1, Var(X3) = 1.9.
        request = next(r for k, r, _ in vectors(True) if k == "shared-ellipsoidal-10000")
        result = reference(request)
        self.assertEqual(result["covered"], 9500)
        for i in range(2):
            self.assertLess(abs(D(result["estimates"][i])), D(".05"))
            self.assertLess(abs(D(result["covariance"][i][i]) - 2), D(".05"))
        self.assertLess(abs(D(result["covariance"][0][1]) - D("1.9")), D(".05"))
        self.assertLess(abs(D(result["correlation"][0][1]) - D(".95")), D(".01"))

    def test_rank_and_boundary(self):
        cases = {k: reference(r) for k, r, _ in vectors() if k.startswith(("ties-", "singular-", "constant-"))}
        for shape, squared in [("ellipsoidal", "1.5"), ("rectangular", ".75")]:
            result = cases["ties-" + shape]
            self.assertEqual(result["covered"], 4)
            self.assertLess(abs(D(result["k"])**2 - D(squared)), D("1e-26"))
            singular = cases["singular-" + shape]
            self.assertEqual(singular["rank"], 1)
            self.assertEqual(singular["correlation"][0], [None] * 3)
            self.assertEqual(singular["correlation"][1][2], "-1")
            self.assertEqual(cases["constant-" + shape]["rank"], 0)

    def test_comparison_rejects_lost_covariance_and_malformed_results(self):
        self.assertTrue(matches(["0.5", None], [".50", None]))
        self.assertFalse(matches("0", "1e-28"))
        self.assertFalse(matches("1e-28", "0"))
        self.assertFalse(matches("NaN", "1"))
        self.assertFalse(matches({"covered": True}, {"covered": 1}))
        self.assertFalse(matches([["1"]], [["1", None]]))
