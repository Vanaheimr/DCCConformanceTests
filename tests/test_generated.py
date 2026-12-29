"""Independent generator properties and a simulated historical data-loss regression."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from lxml import etree as ET

from conformance import validator
from generated_suite import DEFAULT_SEED, FAMILIES, compare, exercise, generate, minimize, xml
from signatures import LIBRARY
from vectors import SI


class GeneratedCertificates(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.xsd = validator()

    def test_seed_and_index_replay(self):
        for index in range(len(FAMILIES)):
            expected = xml(generate(DEFAULT_SEED, index))
            self.assertEqual(expected, xml(generate(DEFAULT_SEED, index)))
            self.assertNotEqual(expected, xml(generate(42, index)))
        with self.assertRaises(ValueError):
            exercise(None, None, self.xsd, False, False, 42, case="100")

    def test_generator_contract_for_rotating_seeds(self):
        for seed in (DEFAULT_SEED, 1, 20261229):
            for index in range(100):
                with self.subTest(seed=seed, index=index):
                    verdict = self.xsd.validate_tree(generate(seed, index))
                    self.assertEqual(verdict.is_valid, FAMILIES[index % len(FAMILIES)] != "invalid")

    def test_malformed_writer_output_is_a_reducible_failure(self):
        def malformed(*args):
            return {"4": {"xml": "<broken>"}}

        path = "DCC.TS/xml/well-formed"
        verdict, _ = compare(malformed, self.xsd, {"4": generate(340, 4)}, {"4": True}, only=path)
        self.assertIs(verdict["4"][path], False)

    def test_reduction_budget_and_no_change(self):
        doc = generate(1, 4)
        same, attempts = minimize(doc, lambda _: False, limit=3)
        self.assertEqual(attempts, 3)
        self.assertEqual(xml(doc), xml(same))

    def test_reduces_a_dropped_column_without_changing_failure_or_validity(self):
        def adapter(model, inputs, *flags):
            rows = {}
            for key, text in inputs.items():
                if flags == ("--validate",):
                    rows[key] = {"valid": True}
                    continue
                if flags == ("--mcbor-dcc-decode",):
                    text = bytes.fromhex(text).decode()
                if not flags and model == LIBRARY:
                    doc = ET.fromstring(text.encode())
                    parameter = doc.find(".//" + SI + "distrParameter1XMLList")
                    if parameter is not None:
                        parameter.getparent().remove(parameter)
                    text = xml(doc)
                rows[key] = {"xml": text, "hex": text.encode().hex()}
            return rows

        failed = []

        def check(name, passed, detail):
            if not passed:
                failed.append(name)

        with TemporaryDirectory() as folder:
            root = Path(folder)
            summary = exercise(adapter, check, self.xsd, False, True, 340, case="4", results=root)
            [reduction] = summary["reductions"]
            self.assertEqual(failed, ["generated/340/4/DCC.TS/xml/fields"])
            self.assertEqual(reduction["property"], "DCC.TS/xml/fields")
            self.assertLess(reduction["reducedBytes"], reduction["originalBytes"])
            self.assertLessEqual(reduction["attempts"], 40)
            minimal = ET.parse(str(root / "generated-340-4.min.xml")).getroot()
            self.assertTrue(self.xsd.validate_tree(minimal).is_valid)
            self.assertIsNotNone(minimal.find(".//" + SI + "distrParameter1XMLList"))
            exported = json.loads((root / "generated.json").read_text(encoding="utf8"))
            self.assertEqual(exported["cases"]["4"]["xml"], xml(generate(340, 4)))
