"""Source expectations for the XSD, model and canonical DCC checks."""
import unittest
from pathlib import Path

from lxml import etree as ET

from suite import golden
from suite.cli import NET, PTB, Schema, validator
from suite.rust_documents import edit_cases, projection, validation_cases
from suite.schema import path_suite
from suite.schema.xsd_paths import differences, snapshot
from vectors import DCC


class RustDocumentCases(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.xsd = validator()
        cls.inputs = dict(path_suite.sources({}))

    def test_schema_bundles(self):
        for file in ("dcc.xsd", "SI_Format.xsd", "xmldsig-core-schema.xsd"):
            source = PTB if file == "dcc.xsd" else NET / file
            self.assertEqual((Path("libs/DCC.RS/schemas") / file).read_text("utf8"), source.read_text("utf8"))

    def test_full_transition_inventory(self):
        schema = Schema(PTB, NET)
        required = {(state, edge) for state, fields in schema.nodes.items() for edge in fields}
        self.assertEqual(len(required), 839)
        positive = {}
        for key, tree, valid in validation_cases(False):
            self.assertNotIn(key, positive)
            if valid is True and not key.startswith("lexical-"):
                positive[key] = ET.tostring(tree, encoding="unicode")
        docs = dict(path_suite.sources(positive))
        actual = {(state, edge) for xml in docs.values()
                  for _, state, edge in schema.trace(ET.fromstring(xml.encode()))}
        self.assertEqual(required, actual)
        self.assertEqual(len(docs), 297)
        self.assertEqual(len(golden.load_manifest()["documents"]), 111)

    def test_validation_corpus(self):
        for extended, total, negative in ((False, 256, 199), (True, 475, 356)):
            keys, rejected = set(), 0
            for key, tree, declared in validation_cases(extended):
                self.assertNotIn(key, keys)
                keys.add(key)
                valid = self.xsd.validate_tree(tree).is_valid
                if declared is not None:
                    self.assertEqual(declared, valid, key)
                rejected += not valid
            self.assertEqual((len(keys), rejected), (total, negative))

    def test_edit_oracle(self):
        for key, _, after in edit_cases(self.inputs):
            before = ET.fromstring(self.inputs[key].encode())
            self.assertTrue(self.xsd.validate_tree(after).is_valid, key)
            self.assertEqual(projection(after)["id"], "Δ & Ω <42>")
            self.assertEqual(projection(before)["groups"], projection(after)["groups"])
            delta = list(differences(snapshot(before), snapshot(after)))
            expected = 3 if after.find(DCC + "document") is not None else 2
            self.assertEqual(len(delta), expected, key)
            self.assertTrue(all(change["change"] == "changed" for change in delta))
