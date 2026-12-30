"""Cross-check budget identities independently of the TypeScript and .NET emitters."""
from copy import deepcopy
from decimal import Decimal, localcontext
import unittest

from suite.metrology.domain_checks import gum_matches
from vectors.gum_budget import FACTORS, vectors


class BudgetTests(unittest.TestCase):
    def test_inventory_and_variance_decomposition(self):
        for extended, count in ((False, 39), (True, 53)):
            rows = list(vectors(extended))
            self.assertEqual(len(rows), count)
            self.assertEqual(len({name for name, _, _ in rows}), count)
            self.assertEqual(sum("rejected" in result for _, _, result in rows), 15)
            with localcontext() as ctx:
                ctx.prec = 100
                for name, _, expected in rows:
                    if "budget" not in expected:
                        continue
                    b = expected["budget"]
                    total = Decimal(b["variance"])
                    shares = sum(Decimal(i["allocated"]) for i in b["inputs"])
                    diag = sum(Decimal(i["diagonal"]) for i in b["inputs"])
                    cross = sum(Decimal(pair["cross"]) for pair in b["pairs"])
                    self.assertEqual(total, shares, name)
                    self.assertEqual(total, diag + cross, name)
                    self.assertTrue(gum_matches(expected, expected), name)

    def test_effective_degrees_and_coverage(self):
        results = {k: v["budget"] for k, _, v in vectors(True) if "budget" in v}
        budget = results["budget-fractional"]
        self.assertEqual(budget, {**results["budget-scaled"], "inputs": budget["inputs"]})
        self.assertEqual(budget["coverage"]["table"], "27")
        self.assertEqual(Decimal(budget["k"]), Decimal("2.0518305164802856"))
        self.assertEqual(results["budget-known-component"]["coverage"]["table"], "20")
        boundary = results["budget-below-table-boundary"]["coverage"]
        self.assertLess(Decimal(boundary["effective"]), 2)
        self.assertEqual(boundary["table"], "1")
        self.assertEqual(results["budget-known-correlated"]["coverage"]["table"], "INF")
        values = [Decimal(FACTORS[str(n), "0.95"]) for n in (1, 2, 10, 511, 512, 1000000, "INF")]
        self.assertTrue(all(x > y for x, y in zip(values, values[1:])))
        self.assertEqual(len(FACTORS), 26)

    def test_detects_changed_sign_share_table_and_scale_of_variance(self):
        cases = {k: v for k, _, v in vectors()}
        for name, path in (("negative-share", ("pairs", 0, "cross")),
                           ("negative-share", ("pairs", 0, "correlation")),
                           ("negative-share", ("inputs", 0, "fraction")),
                           ("fractional", ("inputs", 1, "signed")),
                           ("fractional", ("coverage", "table")),
                           ("tiny", ("variance",))):
            expected = cases["budget-" + name]
            actual = deepcopy(expected)
            node = actual["budget"]
            for step in path[:-1]:
                node = node[step]
            node[path[-1]] = "0"
            self.assertFalse(gum_matches(actual, expected), (name, path))
        self.assertIsNone(cases["budget-cancellation"]["budget"]["inputs"][0]["fraction"])
