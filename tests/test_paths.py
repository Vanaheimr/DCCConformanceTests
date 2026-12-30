"""Independent regression probes for the schema inventory and data loss oracle."""
import json
import unittest
from unittest.mock import patch
from copy import deepcopy

from lxml import etree as ET

from suite import cli as conformance
from suite import golden
from suite.schema import path_suite
from vectors import DCC, SI
from vectors import dsi_paths
from suite.schema.xsd_paths import Schema, coverage, differences, observed_paths, paths, snapshot


def fixture(key, file="input"):
    return ET.fromstring((golden.ROOT / key / (file + ".xml")).read_bytes())


class PathTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schema = Schema(conformance.PTB, conformance.NET)

    def test_inventory(self):
        edges = self.schema.nodes
        self.assertEqual(len(edges), 136)
        self.assertEqual(sum(map(len, edges.values())), 839)
        self.assertEqual(self.schema.path_count(), 3989636)
        steps = set().union(*edges.values())
        self.assertTrue({"ds:Signature", "si:expandedUncXMLList", "@schemaVersion", "@refType", "*"} <= steps)
        self.assertNotIn("si:unitPid", steps)
        self.assertTrue({"si:unitPidSIDF", "si:unitPidQUDT"} <= steps)
        self.assertTrue(all(not target or target in edges for row in edges.values() for target in row.values()))

    def test_dsi_graph_and_mutations(self):
        checker = conformance.validator()
        edges = {(state, edge) for state, fields in self.schema.nodes.items()
                 if state.startswith("si:") for edge in fields}
        self.assertEqual(len(edges), 320)
        golden_inputs = {row["id"]: row["input"] for row in golden.load_manifest()["documents"]}
        empty = dsi_paths.empty_shared_region()
        self.assertTrue(checker.validate_tree(empty).is_valid)
        self.assertEqual(len(empty.find(".//" + SI + "listBivariateUnc")), 0)
        cases = list(dsi_paths.fixtures())
        self.assertEqual(len({name for name, _ in cases}), 32)
        for name, doc in cases:
            with self.subTest(case=name):
                self.assertTrue(checker.validate_tree(doc).is_valid)
                frozen = golden.ROOT / golden_inputs["dsi-" + name]
                self.assertEqual(snapshot(doc), snapshot(ET.fromstring(frozen.read_bytes())))
        mutations = list(dsi_paths.invalid_cases())
        self.assertEqual(len({name for name, _ in mutations}), 12)
        for name, doc in mutations:
            with self.subTest(case=name):
                self.assertFalse(checker.validate_tree(doc).is_valid)

    def test_recursion_and_shared_types(self):
        graph = {"/": {"a": "item", "b": "item"}, "item": {"nested": "item", "@id": None}}
        self.assertEqual(list(paths(graph)),
                         [("/a", "item", False), ("/a/nested", "item", True), ("/a/@id", None, False),
                          ("/b", "item", False), ("/b/nested", "item", True), ("/b/@id", None, False)])

    def test_coverage_excludes_untested_cases(self):
        report = {"schema": {"/": {"a": "loop"}, "loop": {"next": "loop", "@id": None}},
                  "paths": {"/a/next/next/@id": ["ok", "bad", "skip"]},
                  "cases": {"ok": {"xml": True}, "bad": {"xml": False}, "skip": {}}}
        self.assertEqual(list(observed_paths(report)), [("/a/next/next/@id", None, False)])
        self.assertEqual(coverage(report, report["cases"], "xml"), "1/2")
        self.assertEqual(coverage(report, report["cases"], "firefox"), "")

    def test_instance_trace(self):
        doc = fixture("legacy-mixed")
        observed = {path for path, _, _ in self.schema.trace(doc)}
        self.assertIn("/dcc:digitalCalibrationCertificate/@schemaVersion", observed)
        self.assertTrue(any(p.endswith("/si:expandedUncXMLList/si:distributionXMLList") for p in observed))
        ET.SubElement(doc, DCC + "unknown")
        with self.assertRaisesRegex(ValueError, "dcc:unknown"):
            list(self.schema.trace(doc))

    def test_one_shared_value_and_three_rows(self):
        doc = fixture("expanded-mixed")
        after = fixture("expanded-mixed", "canonical")
        self.assertEqual(snapshot(doc), snapshot(after))
        for value in ("0.10 0.100 0.100", "0.100 0.100", "0.100 0.101 0.100"):
            after.find(".//" + SI + "valueExpandedMUXMLList").text = value
            delta = list(differences(snapshot(doc), snapshot(after)))
            self.assertEqual(len(delta), 1)
            self.assertTrue(delta[0]["path"].endswith("/si:valueExpandedMUXMLList[1]"))

    def test_identical_peer_loss_is_detected(self):
        doc = fixture("standard-mixed")
        damaged = deepcopy(doc)
        del damaged.attrib["schemaVersion"]
        column = damaged.find(".//" + SI + "distrParameter2XMLList")
        column.getparent().remove(column)
        damaged.find(".//" + SI + "distributionXMLList").text = "triangular rectangular normal"
        ET.SubElement(damaged, DCC + "extra")
        delta = list(differences(snapshot(doc), snapshot(damaged)))
        for suffix, change in [("/@schemaVersion", "missing"), ("/si:distrParameter2XMLList[1]", "missing"),
                               ("/si:distributionXMLList[1]", "changed"), ("/dcc:extra[1]", "added")]:
            self.assertTrue(any(d["path"].endswith(suffix) and d["change"] == change for d in delta))

    def test_shared_regression_reaches_the_report(self):
        original = fixture("voltage")
        damaged = deepcopy(original)
        del damaged.find(".//" + DCC + "item").attrib["id"]
        xml = ET.tostring(damaged, encoding="unicode")

        def runner(peer, batch, *options):
            # Both peers agree, including after signing and verification.
            return {k: dict(valid=True, xml=xml, hex="00", keys=["public"]) for k in batch}

        failures = []

        def check(name, passed, detail):
            if not passed:
                failures.append(name)

        with patch.object(path_suite, "sources", return_value=[("probe", ET.tostring(original, encoding="unicode"))]), \
                patch("suite.schema.path_suite.Path.write_text") as save:
            path_suite.exercise(runner, check, conformance.validator(), False, {}, conformance.PTB, conformance.NET)
        report = json.loads(save.call_args.args[0])
        self.assertIn("paths/minimum-coverage", failures)
        self.assertIn("paths/schema-complete", failures)
        self.assertIn("paths/xmldsig-complete", failures)
        self.assertEqual(report["summary"]["reachedXmldsigEdges"], 0)
        self.assertEqual(report["summary"]["xmldsigEdges"], 68)
        self.assertIn("paths/dcc-complete", failures)
        self.assertLess(report["summary"]["reachedDccEdges"], report["summary"]["dccEdges"])
        self.assertIn("paths/dsi-complete", failures)
        self.assertLess(report["summary"]["reachedDsiEdges"], report["summary"]["dsiEdges"])
        for peer in conformance.MODELS:
            for label in ("write", "canonical", "mCBOR", "XMLDSig", "COSE"):
                channel = peer + "/" + label
                self.assertIn("paths/" + channel + "/probe", failures)
                self.assertFalse(report["cases"]["probe"][channel])
            loss = report["losses"]["probe"][peer + "/write"]
            self.assertTrue(any(row["path"].endswith("/dcc:item[1]/@id") for row in loss))

    def test_occurrence_and_namespace(self):
        doc = fixture("voltage")
        self.assertEqual(snapshot(doc), snapshot(fixture("prefix-aliases")))
        node = doc.find(".//" + DCC + "reportTitle")
        before = snapshot(doc)
        node.insert(0, node[1])
        delta = list(differences(before, snapshot(doc)))
        self.assertTrue(any(d["path"].endswith("/dcc:content[2]/@lang") for d in delta))

    def test_recursive_instance_depth_is_retained(self):
        doc = fixture("voltage")
        item = doc.find(".//" + DCC + "item")
        sub = ET.SubElement(item, DCC + "subItems")
        ET.SubElement(sub, DCC + "item", id="nested")
        self.assertTrue(any(p.endswith("/dcc:item/dcc:subItems/dcc:item/@id")
                            for p, _, _ in self.schema.trace(doc)))
