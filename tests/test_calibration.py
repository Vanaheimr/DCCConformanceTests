"""Test the independent metrology expectations without invoking either runner."""
import unittest
from decimal import Decimal

from suite.metrology.domain_checks import matches
from vectors.calibration import vectors


class CalibrationTests(unittest.TestCase):
    def test_matrix_has_stable_ids_and_full_exchanges(self):
        def collect(extended):
            rows = list(vectors(extended))
            by_id = {key: (request, expected, exchange) for key, request, expected, exchange in rows}
            self.assertEqual(len(by_id), len(rows))
            return by_id

        ci, nightly = collect(False), collect(True)
        self.assertEqual((len(ci), len(nightly)), (60, 144))
        for key, row in ci.items():
            self.assertEqual(row, nightly[key])
        self.assertEqual(sum(row[2] for row in ci.values()), 32)
        self.assertEqual({row[1]["rejected"] for row in ci.values() if "rejected" in row[1]},
                         {"points", "range", "unit", "limit"})

    def test_expected_corrections_and_guard_bands(self):
        for key, request, result, exchange in vectors(True):
            with self.subTest(key=key):
                if exchange:
                    self.assertIn("corrected", result)
                if "corrected" in result:
                    correction = Decimal(result["correction"])
                    raw = Decimal(request["live"].lstrip("(").split()[0])
                    self.assertEqual(correction, -Decimal(result["systematic"]))
                    self.assertEqual(raw + correction, Decimal(result["corrected"]["value"]))
                if result.get("mpe"):
                    verdict = result["mpe"]
                    guard = Decimal(verdict["limit"])
                    if request.get("guarded"):
                        guard -= Decimal(verdict["uncertainty"])
                    self.assertEqual(guard, Decimal(verdict["guard"]))
                    self.assertEqual(verdict["compliant"], abs(Decimal(verdict["systematic"])) <= guard)

    def test_comparison_checks_types_sign_and_precision(self):
        self.assertTrue(matches({"value": "0.0100"}, {"value": ".01"}))
        self.assertFalse(matches("0", "1e-28"))
        self.assertFalse(matches("-0.1", "0.1"))
        self.assertFalse(matches("9007199254740992", "9007199254740993"))
        self.assertFalse(matches("NaN", "0"))
        self.assertFalse(matches(1, True))
        self.assertFalse(matches({}, {"k": None}))
        self.assertFalse(matches({"rejected": "unit"}, {"rejected": "range"}))
        self.assertFalse(matches({"error": "parse"}, {"rejected": "points"}))
        self.assertTrue(matches("0.3333333333333333333333333333", "0.333333333333333333333333333333",
                                Decimal("1e-26")))
