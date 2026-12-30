"""Audit interval indexing, independent moments and the reproducible Monte Carlo corpus."""
import unittest
from decimal import Decimal as D

from suite.metrology.domain_checks import monte_carlo_matches
from vectors.monte_carlo import reference, summary, vectors


class MonteCarloTests(unittest.TestCase):
    def test_inventory(self):
        def collect(extended):
            rows = list(vectors(extended))
            found = {key: (request, rejected) for key, request, rejected in rows}
            self.assertEqual(len(found), len(rows))
            return found

        ci, nightly = collect(False), collect(True)
        self.assertEqual((len(ci), len(nightly)), (33, 40))
        self.assertEqual(sum(bad for _, bad in ci.values()), 13)
        self.assertEqual(sum(bool(r.get("capture")) for r, _ in ci.values()), 3)
        for key in ci:
            self.assertEqual(ci[key], nightly[key])

    def test_known_moments_and_nonlinear_intervals(self):
        cases = {k: reference(r)[0] for k, r, _ in vectors() if k.endswith("-4096")}
        # E(X^2)=1/3 and Var(X^2)=1/5-1/9 for a uniform input on [-1,1].
        # For jointly Gaussian V,I, E(VI) includes the covariance and Var(VI)
        # includes Var(V)Var(I) + Cov(V,I)^2 beyond the linearized variance.
        moments = {
            "uniform": (0, D(1)/3), "triangle": (0, D(1)/6), "gaussian": (0, D(1)),
            "square": (D(1)/3, D(4)/45), "power": (D("23.9995"), D(".07360425")),
        }
        for model, (mean, variance) in moments.items():
            row = cases[model + "-4096"]
            self.assertLess(abs(D(row["mean"]) - mean), D(".025"))
            self.assertLess(abs(D(row["u"]) - variance.sqrt()), D(".02"))
        s, t = cases["square-4096"], cases["square-shortest-4096"]
        self.assertLess(D(t["upper"]) - D(t["lower"]), D(s["upper"]) - D(s["lower"]))
        self.assertLess(abs(D(t["upper"]) - D(".9025")), D(".02"))

    def test_interval_window_and_sample_variance(self):
        result = summary(list(map(D, ["1", "3", "2"])), ".5", "symmetric")
        self.assertEqual((result["lower"], result["upper"], result["u"]), ("1", "3", "1"))
        with self.assertRaises(ValueError):
            summary([D(1), D(2)], ".99", "shortest")
        self.assertTrue(monte_carlo_matches(result, result))
        self.assertFalse(monte_carlo_matches(dict(result, upper="2"), result))
        self.assertFalse(monte_carlo_matches(dict(result, u="0"), result))
        self.assertFalse(monte_carlo_matches({"rejected": 1}, {"rejected": True}))

    def test_adaptive_budget_is_distinct_from_convergence(self):
        rows = {k: reference(r)[0] for k, r, _ in vectors() if k.startswith("adaptive-")}
        self.assertTrue(rows["adaptive-constant"]["converged"])
        self.assertFalse(rows["adaptive-budget"]["converged"])
        self.assertTrue(rows["adaptive-one-digit"]["converged"])
        self.assertEqual(rows["adaptive-budget"]["u"], rows["adaptive-one-digit"]["u"])
        self.assertEqual(D(rows["adaptive-budget"]["tolerance"]), D(".005"))
