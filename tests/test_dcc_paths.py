"""Independent XML and wire assertions for the DCC-owned schema transitions."""
from collections import Counter
from collections.abc import Mapping
from itertools import chain
import unittest

import cbor2
from lxml import etree as ET

from suite import cli as conformance
from suite import golden
from suite.schema import path_suite
from vectors import SI, baseline, dcc_paths, mutations, shared
from suite.schema.xsd_paths import Schema, snapshot


def references(node):
    """Compare reference tuples as a multiset, preserving order within each attribute."""
    if isinstance(node, Mapping):
        if any(key in node for key in ("id", "refId", "refType")):
            yield node.get("id"), tuple(node.get("refId", ())), tuple(node.get("refType", ()))
        # dcc:ref elements use a compact array of individual IDREFs.
        for target in node.get("refs", ()):
            yield None, (target,), ()
        for value in node.values():
            yield from references(value)
    elif isinstance(node, (tuple, list)):
        for value in node:
            yield from references(value)


class DccPathsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.validator = conformance.validator()
        cls.schema = Schema(conformance.PTB, conformance.NET)
        cls.cases = dict(dcc_paths.fixtures())
        cls.docs = {d["id"][4:]: d for d in golden.load_manifest()["documents"] if d["id"].startswith("dcc-")}

    def wire(self, name):
        return cbor2.loads((golden.ROOT / self.docs[name]["mcbor"]).read_bytes())

    def data(self, name):
        results = self.wire(name)["measurementResults"]["measurementResults"]
        return results[0]["results"][0]["data"]

    def test_regular_corpus_covers_every_dcc_transition(self):
        # Exclude frozen duplicates: removing a generator must be observable.
        positive = {k: ET.tostring(doc, encoding="unicode")
                    for k, doc, expected in chain(baseline(False), shared(), mutations(False))
                    if expected or (expected is None and self.validator.validate_tree(doc).is_valid)}
        expected = {(state, edge) for state, fields in self.schema.nodes.items()
                    if state.startswith("dcc:") for edge in fields}
        self.assertEqual(len(expected), 450)
        reached = set()
        for key, raw in path_suite.sources(positive):
            if key.startswith("golden/dcc-"):
                continue
            doc = ET.fromstring(raw.encode())
            self.assertTrue(self.validator.validate_tree(doc).is_valid, key)
            reached.update((state, edge) for _, state, edge in self.schema.trace(doc))
        self.assertEqual(expected - reached, set())

    def test_sources_and_references(self):
        self.assertEqual(len(self.cases), 26)
        self.assertEqual(self.cases.keys(), self.docs.keys())
        for name, doc in self.cases.items():
            with self.subTest(case=name):
                frozen = (golden.ROOT / self.docs[name]["input"]).read_bytes()
                self.assertEqual(snapshot(doc), snapshot(ET.fromstring(frozen)))
                ids = doc.xpath("//@id")
                self.assertEqual(len(ids), len(set(ids)))
                targets = {ref for refs in doc.xpath("//@refId") for ref in refs.split()}
                self.assertFalse(targets - set(ids))
                expected = Counter((n.get("id"), tuple(n.get("refId", "").split()), tuple(n.get("refType", "").split()))
                                   for n in doc.xpath("//*[@id or @refId or @refType]"))
                self.assertEqual(Counter(references(self.wire(name))), expected)

    def test_mutation_causes(self):
        cases = list(dcc_paths.invalid_cases())
        self.assertEqual(len(cases), 27)
        self.assertEqual(len(dict(cases)), len(cases))
        for name, doc in cases:
            with self.subTest(case=name):
                verdict = self.validator.validate_tree(doc)
                self.assertFalse(verdict.is_valid)
                if name in ("dcc-foreign-undeclared", "dcc-mathml-undeclared"):
                    self.assertIn("strict wildcard", verdict.errors[0].message)

    def test_wildcard_scope_and_rich_content(self):
        element = self.data("custom-xml")["items"][-1]["xml"]["element"]
        for node in (element, *element["children"]):
            self.assertEqual((node["ns"], node["prefix"]), (SI[1:-1], "si"))
            self.assertNotIn("nsDecls", node)
        self.assertEqual(element["name"], "real")
        self.assertEqual([(n["name"], list(n["children"])) for n in element["children"]],
                         [("value", ["1.200"]), ("unit", [r"\volt"])])
        self.assertNotIn("element", self.data("empty-xml")["items"][-1]["xml"])
        expr = self.data("empty-mathml")["items"][-1]["formula"]["expression"]
        self.assertEqual(expr["kind"], "mathml")
        self.assertNotIn("element", expr["mathml"])
        parts = self.data("rich-content")["items"][-1]["text"]["items"]
        self.assertEqual([p["kind"] for p in parts], ["content", "file", "formula", "content"])
        self.assertEqual(parts[1]["file"]["data"], bytes.fromhex("00ff8041"))

    def test_formula_intervals_and_uncertainty_choice(self):
        formula = self.data("formula-domain")["items"][-1]["formula"]
        variable = formula["variables"][0]
        self.assertEqual(list(variable["inputQuantityRefList"]["refs"]), ["reading"])
        for bounds in (variable["domain"], formula["codomain"]):
            value = bounds["quantities"]["items"][0]["value"]
            self.assertEqual((str(value["lower"]), str(value["upper"])), ("0.000", "5.000"))
            self.assertEqual((value["lowerInclusive"], value["upperInclusive"]), (True, False))
        for kind in ("relativeUncertainty", "formulaUncertainty"):
            record = self.data("data-" + kind)["uncertainties"]["items"][0]["content"]
            self.assertEqual(record["kind"], kind)
            self.assertIn(kind, record)
        relative = self.data("relative-legacy-columns")["items"][0]["quantity"]["relativeUncertainty"]
        self.assertEqual(relative["kind"], "xmlList")
        self.assertEqual([str(v) for v in relative["list"]["values"]], ["0.0200", "0.0150"])
