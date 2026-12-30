"""Independent checks for D-SI measurement, identifier and list fixtures."""
import unittest
from copy import deepcopy
from decimal import Decimal
from pathlib import Path

from suite import cli as conformance
from vectors import DCC, SI
from vectors.measurements import fixtures, invalid_cases
from suite.schema.xsd_paths import Schema, differences, snapshot


class MeasurementTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schema = Schema(conformance.PTB, conformance.NET)
        cls.xsd = conformance.validator()
        cls.docs = dict(fixtures())

    def test_inventory_and_validity(self):
        self.assertEqual(len(self.docs), 44)
        self.assertEqual(len(list(fixtures())), len(self.docs))
        baseline = set(Path("vectors/xsd-coverage.txt").read_text("utf8").splitlines())
        for key, doc in self.docs.items():
            with self.subTest(key=key):
                verdict = self.xsd.validate_tree(doc)
                self.assertTrue(verdict.is_valid, verdict.errors)
                self.assertFalse({p for p, _, _ in self.schema.trace(doc)} - baseline)

    def test_mutations_fail_before_parsing(self):
        cases = dict(invalid_cases())
        self.assertEqual(len(cases), 21)
        for key, doc in cases.items():
            with self.subTest(key=key):
                self.assertFalse(self.xsd.validate_tree(doc).is_valid)

    def test_all_pid_substitutions(self):
        roles = ("quantityType", "unitPid", "unitPhPid")
        expected = set()
        for role in roles:
            for framework in ("SIDF", "QUDT"):
                expected.update([role + framework, role + framework + "XMLList",
                                 "list" + role[0].upper() + role[1:] + framework])
        seen = set()
        for doc in self.docs.values():
            for node in doc.iter():
                if node.tag.startswith(SI) and node.tag[len(SI):] in expected:
                    local = node.tag[len(SI):]
                    seen.add(local)
                    prefix = "https://si-digital-framework.org/" if "SIDF" in local else "http://qudt.org/vocab/"
                    self.assertTrue(all(uri.startswith(prefix) for uri in node.text.split()))
        self.assertEqual(seen, expected)

    def test_joint_covariance(self):
        doc = self.docs["joint-complex-columns-sidf"]
        cols = doc.findall(".//" + SI + "columnXMLList")
        self.assertEqual(len(cols), 4)
        for i, col in enumerate(cols):
            values = col.findtext(".//" + SI + "valueXMLList").split()
            units = col.findtext(".//" + SI + "unitXMLList").split()
            self.assertEqual(len(values), 4)
            self.assertEqual(len(units), 4)
            self.assertEqual(values[i], "0.0900" if i % 2 else "0.0400")
            self.assertEqual(units[i], r"\radian\tothe{2}" if i % 2 else r"\volt\tothe{2}")
            self.assertGreater(Decimal(values[i]), sum(abs(Decimal(v)) for j, v in enumerate(values) if i != j))

    def test_correlation_targets_and_scale(self):
        rows = self.docs["constants-correlated-qudt"].findall(".//" + SI + "constant")
        matrix = {}
        for row in rows:
            key = row.findtext(SI + "uniqueID")
            targets = row.findtext(".//" + SI + "correlatedQuantityID").split()
            values = row.findtext(".//" + SI + "valueCorrelation").split()
            matrix[key] = dict(zip(targets, values, strict=True))
        self.assertEqual(matrix["u0"], {"u1": "0.250", "u2": "-0.10"})
        for key, coeffs in matrix.items():
            for other, value in coeffs.items():
                self.assertEqual(matrix[other][key], value)

    def test_path_oracle_distinguishes_row_and_list_scope(self):
        doc = self.docs["complex-local-override"]
        changed = deepcopy(doc)
        row = changed.findall(".//" + SI + "complex")[1]
        row.remove(row.find(SI + "measurementUncertaintyBivariate"))
        losses = list(differences(snapshot(doc), snapshot(changed)))
        self.assertTrue(any(d["change"] == "missing" and
                            d["path"].endswith("/si:complex[2]/si:measurementUncertaintyBivariate[1]")
                            for d in losses))

    def test_nested_references(self):
        doc = self.docs["nested-dcc-sidf"]
        targets = {q.get("id") for q in doc.findall(".//" + DCC + "list/" + DCC + "list/" + DCC + "quantity")}
        refs = [r.get("refId") for r in doc.findall(".//" + DCC + "ref")]
        self.assertEqual(len(targets), 4)
        self.assertEqual(refs, ["value0-0", "value1-0"])
        self.assertTrue(set(refs) <= targets)
