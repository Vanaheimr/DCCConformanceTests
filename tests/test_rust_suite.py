"""Audit scalar tag 44252 vectors independently of the three adapters."""
import unittest
from decimal import Decimal

import cbor2

from suite.rust_suite import readings
from vectors import READINGS, SI


class RustReadings(unittest.TestCase):
    def test_wire_scale_and_inventory(self):
        originals, golden = readings()
        zeros = {f"negative-zero-{scale}" for scale in range(29)}
        self.assertEqual(set(golden), set(READINGS) | zeros | {"standard-mu", "expanded-mu",
                         "negative-zero-expanded", "negative-zero-standard"})
        for key, raw in golden.items():
            with self.subTest(key=key):
                tag = cbor2.loads(bytes.fromhex(raw))
                real = originals[key].find(".//" + SI + "real")
                if key.startswith("negative-zero-"):
                    self.assertEqual(tag["dsi"], "real")
                    self.assertEqual(tag["unit"], real.findtext(SI + "unit"))
                    self.assertEqual(str(tag["value"]), real.findtext(SI + "value"))
                    if key == "negative-zero-standard":
                        self.assertEqual(str(tag["uncertainty"]["valueStandardMU"]), "0.010")
                    else:
                        self.assertTrue(Decimal(tag["value"]).is_signed())
                        self.assertTrue(Decimal(tag["value"]).is_zero())
                    continue
                self.assertEqual(tag.tag, 44252)
                self.assertEqual(Decimal(tag.value[0]).as_tuple(), Decimal(real.findtext(SI + "value")).as_tuple())
                if key in READINGS:
                    self.assertEqual([real.findtext(SI + name) for name in ("value", "unit")], READINGS[key])

    def test_expanded_and_standard_uncertainty_fields(self):
        originals, golden = readings()
        standard = cbor2.loads(bytes.fromhex(golden["standard-mu"])).value
        self.assertEqual(str(standard[3]), originals["standard-mu"].findtext(".//" + SI + "valueStandardMU"))
        expanded = cbor2.loads(bytes.fromhex(golden["expanded-mu"])).value
        self.assertEqual(set(expanded[3]), {1, 2, 3})
        self.assertIsInstance(expanded[3][3], Decimal)
        for label, name in enumerate(("valueExpandedMU", "coverageFactor", "coverageProbability"), 1):
            self.assertEqual(str(expanded[3][label]), originals["expanded-mu"].findtext(".//" + SI + name))
