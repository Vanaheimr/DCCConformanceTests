"""Tests for the comparison rules and vector generator, independent of the adapters."""
import json
import unittest
from copy import deepcopy
from itertools import chain

from lxml import etree as ET

import composite
import signatures
from conformance import content, known_city_loss, projection, validator
from vectors import DCC, SI, READINGS, ROOT, baseline, lexical, mutations, shared


class SuiteTests(unittest.TestCase):
    def test_signature_profiles(self):
        classics = {"p256", "p384", "p521", "ed25519", "ed448"}
        pq = {"ml-dsa-44", "ml-dsa-65", "ml-dsa-87"}
        self.assertEqual(set(signatures.CLASSICAL), classics)
        self.assertEqual(signatures.hybrids(False), ("p256+ml-dsa-65",))
        pairs = signatures.hybrids(True)
        self.assertEqual(len(pairs), 15)
        self.assertEqual(set(pairs), {f"{a}+{b}" for a in classics for b in pq})
        paths = signatures.coverage([], extended=True, native_pq=True)
        for profile in classics | pq | set(pairs):
            self.assertEqual(paths[profile], {"passed": 0, "expected": 8 if "+" in profile else 4})

    def test_missing_pq_provider_keeps_classical_interop(self):
        paths = signatures.coverage([], extended=True, native_pq=False)
        for profile, counts in paths.items():
            self.assertEqual(counts["expected"], 4 if profile in signatures.CLASSICAL else 1)

    def test_composite_matrix(self):
        self.assertEqual(len(composite.CORE), 4)
        self.assertEqual({name[:7] for name in composite.CORE}, {"mldsa44", "mldsa65", "mldsa87"})
        self.assertEqual(len(composite.REGISTRY), 18)
        self.assertEqual({oid for oid, _ in composite.REGISTRY.values()}, set(range(37, 55)))
        for extended in (False, True):
            paths = signatures.coverage([], extended, native_pq=True, atomic_only=True)
            self.assertEqual(set(paths), set(composite.profiles(extended)))
            for profile, counts in paths.items():
                self.assertNotIn("+", profile)
                self.assertEqual(counts, {"passed": 0, "expected": 4})

    def test_composite_reference_vectors_are_public(self):
        vectors = composite.reference_inputs()
        self.assertEqual(vectors.keys(), composite.REGISTRY.keys())
        for row in vectors.values():
            self.assertEqual(set(row), {"pk", "spki", "m", "ctx", "s", "sWithContext"})
            self.assertNotEqual(row["s"], row["sWithContext"])

    @classmethod
    def setUpClass(cls):
        cls.docs = {k: doc for k, doc, _ in shared()}

    def test_only_administrative_children_are_unordered(self):
        original = self.docs["multiple-results"]
        doc = deepcopy(original)
        admin = doc.find(DCC + "administrativeData")
        admin.insert(0, admin[-1])
        self.assertEqual(content(original), content(doc))
        results = doc.find(".//" + DCC + "results")
        results.insert(0, results[-1])
        self.assertNotEqual(content(original), content(doc))
        self.assertEqual(projection(original)["counts"], [4, 1])
        self.assertNotEqual(projection(original), projection(doc))

    def test_expanded_names_and_decimal_scale(self):
        original = self.docs["dc-voltage"]
        for alias in ("prefix-aliases", "prefix-default"):
            self.assertEqual(content(original), content(self.docs[alias]))
        doc = deepcopy(original)
        value = doc.find(".//" + SI + "value")
        value.text = "800.0"
        self.assertNotEqual(content(original), content(doc))
        self.assertNotEqual(projection(original), projection(doc))
        value.text = "800.00"
        value.tag = DCC + "value"
        self.assertNotEqual(content(original), content(doc))

    def test_scalar_goldens(self):
        golden = json.loads((ROOT / "mcbor.json").read_text("utf8"))
        self.assertEqual(READINGS.keys(), golden.keys())
        for key, reading in READINGS.items():
            with self.subTest(key=key):
                self.assertEqual(projection(self.docs[key])["readings"], [reading])
                self.assertEqual(bytes.fromhex(golden[key])[:3], bytes.fromhex("d9acdc"))

    def test_unique_and_stable_profiles(self):
        def collect(extended):
            rows = {}
            for key, doc, expected in chain(baseline(extended), shared(), mutations(extended), lexical()):
                self.assertNotIn(key, rows)
                rows[key] = (content(doc), expected)
            return rows

        full = collect(True)
        for key, case in collect(False).items():
            self.assertEqual(case, full[key], key)

    def test_mutations_are_distinct_and_cover_both_verdicts(self):
        xsd = validator()
        seen = {ET.tostring(self.docs["dc-voltage"])}
        verdicts = set()
        for key, doc, expected in mutations(True):
            with self.subTest(key=key):
                xml = ET.tostring(doc)
                self.assertNotIn(xml, seen)
                seen.add(xml)
                verdict = xsd.validate_tree(doc).is_valid
                if expected is not None:
                    self.assertEqual(expected, verdict)
                verdicts.add(verdict)
        self.assertEqual(verdicts, {True, False})

    def test_known_loss_does_not_hide_other_differences(self):
        key = "mut-duplicate-32-city"
        original = next(doc for name, doc, _ in mutations(True) if name == key)
        actual = self.docs["dc-voltage"]
        self.assertTrue(known_city_loss(key, "DCC.NET", original, actual))
        self.assertFalse(known_city_loss(key, "DCC.TS", original, actual))
        self.assertFalse(known_city_loss(key, "DCC.NET", original, self.docs["frequency"]))
