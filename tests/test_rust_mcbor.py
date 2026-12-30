"""Independent checks for the mCBOR-DCC v1 anchor and replacement items."""
from decimal import Decimal
import unittest

import cbor2
from lxml import etree as ET

from suite import golden, rust_mcbor
from suite.cli import validator


class DocumentBytes(unittest.TestCase):
    def test_wire_vectors(self):
        xsd = validator()
        rows = list(rust_mcbor.vectors())
        self.assertEqual(len({k for k, *_ in rows}), 13)
        self.assertEqual(len({wire for _, _, wire, _ in rows}), 13)
        units = {
            r"\kilogram": (16, 3),
            r"\metre\second\tothe{-1}": (((15, 1), (8, -1)),),
            r"\metre\tothe{1/2}": (((15, (1, 2)),),),
            r"\kilo\watt\hour": (2, 3),
            r"\volt": (5,),
            r"\metre\tothe{2}": (140,),
        }
        for case, xml, wire, writer in rows:
            with self.subTest(case=case):
                tree = ET.fromstring(xml.encode())
                self.assertTrue(xsd.validate_tree(tree).is_valid)
                token = tree.findtext(".//{https://ptb.de/si}value")
                unit = tree.findtext(".//{https://ptb.de/si}unit")
                doc = cbor2.loads(wire)
                self.assertEqual(golden.SELF_DESCRIBED + golden.encode(doc), wire)
                result = doc["measurementResults"]["measurementResults"][0]["results"][0]
                reading = result["data"]["items"][0]["quantity"]["value"]
                if isinstance(reading, cbor2.CBORTag):
                    self.assertEqual(reading.tag, 44252)
                    number, *factors = reading.value
                    expected = (((15, 2),),) if writer == "DCC.NET" else units[unit]
                    self.assertEqual(tuple(factors), expected)
                else:
                    self.assertEqual((reading["dsi"], reading["unit"]), ("real", unit))
                    number = reading["value"]
                self.assertEqual(Decimal(number).as_tuple(), Decimal(token).as_tuple())
                if token == "-0.000":
                    self.assertEqual(number, token)

    def test_mutations_are_distinct(self):
        base = next(d for d in golden.load_manifest()["documents"] if d["id"] == "voltage")
        original = (golden.ROOT / base["mcbor"]).read_bytes()
        bad = dict(rust_mcbor.mutations(original))
        self.assertEqual(len(bad), 18)
        self.assertEqual(len(set(bad.values())), len(bad))
        self.assertNotIn(original.hex(), bad.values())
