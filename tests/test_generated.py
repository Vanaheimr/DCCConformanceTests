"""Independent generator properties and a simulated historical data-loss regression."""
from collections import Counter
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import cbor2
from lxml import etree as ET

from suite.cli import NET, PTB, validator
from suite.generated_browser import exchange
from suite.generated_signatures import MODELS, assess, controls, selected, variants
from suite.generated_suite import DEFAULT_SEED, FAMILIES, compare, exercise, generate, indices, minimize, smaller, xml
from suite.crypto.signatures import LIBRARY, NET as DOTNET, RUST
from vectors import DCC, SI, generated
from vectors.generated_mutations import mutations
from suite.schema.xsd_paths import Schema, snapshot


class GeneratedCertificates(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.xsd = validator()
        cls.schema = Schema(PTB, NET)

    def test_signed_zero_regressions_keep_the_original_paths(self):
        phases = generate(58, 419).find(".//" + SI + "complexListXMLList/" + SI + "valuePhaseXMLList")
        self.assertEqual(phases.text.split()[-1], "-0.00")
        constant = generate(59, 426).find(".//" + SI + "hybrid/" + SI + "constant[2]/" + SI + "value")
        self.assertEqual(constant.text, "-0.000")
        imaginary = generate(64, 772).find(".//" + SI + "complexListXMLList/" + SI + "valueImagXMLList")
        self.assertEqual(imaginary.text.split(), ["86.61980", "-29.95420", "-0.00"])

    def test_seed_and_index_replay(self):
        for index in range(len(FAMILIES)):
            expected = xml(generate(DEFAULT_SEED, index))
            self.assertEqual(expected, xml(generate(DEFAULT_SEED, index)))
            self.assertNotEqual(expected, xml(generate(42, index)))
        with self.assertRaises(ValueError):
            exercise(None, None, self.xsd, False, False, 42, case="1000")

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
                    rows[key] = {"valid": True, "streamValid": True}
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
            expected = ["generated/340/4/DCC.TS/xml/fields"]
            expected.extend(f"generated/340/4/{writer}/xml->{reader}/fields"
                            for writer in MODELS for reader in MODELS if LIBRARY in (writer, reader))
            self.assertCountEqual(failed, expected)
            self.assertEqual(reduction["property"], "DCC.TS/xml/fields")
            self.assertLess(reduction["reducedBytes"], reduction["originalBytes"])
            self.assertLessEqual(reduction["attempts"], 40)
            minimal = ET.parse(str(root / "generated-340-4.min.xml")).getroot()
            self.assertTrue(self.xsd.validate_tree(minimal).is_valid)
            self.assertIsNotNone(minimal.find(".//" + SI + "distrParameter1XMLList"))
            exported = json.loads((root / "generated.json").read_text(encoding="utf8"))
            self.assertEqual(exported["cases"]["4"]["xml"], xml(generate(340, 4)))

    def test_nine_paths_per_format_and_rust_replay(self):
        calls = []

        def adapter(model, inputs, *flags):
            calls.append((model, flags))
            rows = {}
            for key, text in inputs.items():
                if flags == ("--validate",):
                    rows[key] = {"valid": True, "streamValid": True}
                    continue
                if flags == ("--mcbor-dcc-decode",):
                    text = bytes.fromhex(text).decode()
                if model == RUST:
                    self.assertIn(flags, [("--document",), ("--mcbor-dcc-encode",), ("--mcbor-dcc-decode",)])
                rows[key] = {"xml": text, "hex": text.encode().hex()}
            return rows

        self.assertEqual(set(MODELS), {DOTNET, LIBRARY, RUST})
        docs = {"17": generate(340, 17)}
        valid = {"17": True}
        results, _ = compare(adapter, self.xsd, docs, valid)
        self.assertTrue(all(results["17"].values()))
        for writer in MODELS:
            for reader in MODELS:
                for path in (f"{writer}/xml->{reader}/fields", f"{writer}->{reader}/canonical",
                             f"{writer}->{reader}/bytes"):
                    self.assertTrue(results["17"][path])
        calls.clear()
        path = f"{RUST}/xml->{LIBRARY}/fields"
        replay, _ = compare(adapter, self.xsd, docs, valid, only=path)
        self.assertTrue(replay["17"][path])
        self.assertEqual(calls, [(RUST, ("--document",)), (LIBRARY, ())])

    def test_rust_canonical_difference_is_reducible_even_with_equal_columns(self):
        doc = generate(340, 17)

        def expand(model, inputs, flag):
            self.assertEqual(flag, "--mcbor-dcc-encode")
            value = inputs["17"]
            if model == RUST:
                value = value.replace(">0.3000<", ">0.3000 0.3000 0.3000<")
            return {"17": {"xml": value, "hex": "01"}}

        for peer in (DOTNET, LIBRARY):
            path = f"{peer}={RUST}/writer-canonical"
            result, _ = compare(expand, self.xsd, {"17": doc}, {"17": True}, only=path)
            self.assertTrue(result["17"][RUST + "/canonical/fields"])
            self.assertFalse(result["17"][path])

    def test_rust_rejection_is_required_for_a_negative_mutation(self):
        def accepts(model, inputs, flag):
            self.assertEqual(flag, "--validate")
            return {k: {"valid": model == RUST, "streamValid": False} for k in inputs}

        doc = generate(340, 100)
        _, edit = mutations(self.schema, doc, 340, 100)
        result, _ = compare(accepts, self.xsd, {"100": edit.doc}, {"100": False})
        self.assertEqual([k for k, ok in result["100"].items() if not ok], ["DCC.RS/validation"])

    def test_browser_replay_requires_the_original_stratified_sample(self):
        source = {"seed": 340, "cases": {"100": {"xml": xml(generate(340, 100))}}}
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            exchange(None, self.xsd, source, {})
        source["cases"]["100"]["xml"] = xml(generate(341, 100))
        with self.assertRaisesRegex(ValueError, "Stale"):
            exchange(None, self.xsd, source, {"100": {}})

    def test_browser_controls_require_all_readers_to_distinguish_trust(self):
        doc = generate(340, 100)
        payload = doc.findtext(".//" + DCC + "uniqueIdentifier").encode()
        raw = cbor2.dumps(cbor2.CBORTag(98, [b"", {}, payload, [[b"", {}, b"signature"]]]))
        cases = controls("cose", {"keys": ["public"], "hex": raw.hex()}, doc, payload.hex(), self.xsd)
        self.assertEqual(set(cases), {"trusted", "embedded", "changed-payload", "changed-signature"})
        self.assertIsNone(cases["embedded"]["request"]["keys"])
        self.assertEqual(cases["trusted"]["request"]["keys"], ["public"])
        self.assertTrue(cases["trusted"]["expected"]["authenticated"])
        self.assertFalse(cases["embedded"]["expected"]["authenticated"])
        self.assertEqual(cases["changed-payload"]["expected"]["integrity"], "invalid")

        def adapter(reader, inputs, flag):
            self.assertEqual(flag, "--assessment")
            return {k: dict(integrity="valid", authenticated=reader == RUST, keyTrust="untrusted",
                            schema="valid") for k in inputs}

        outcome = {"100": {}}
        assess(adapter, {"100/signed/browser-ts/cose/embedded": cases["embedded"]}, outcome)
        self.assertEqual(len(outcome["100"]), 12)
        self.assertEqual([name for name, ok in outcome["100"].items() if not ok],
                         ["signed/browser-ts/cose/embedded/DCC.RS/authenticated"])

    def test_stratified_sample_and_replay(self):
        for extended, count in ((False, 100), (True, 1000)):
            ids = indices(extended)
            self.assertEqual(len(set(ids)), count)
            self.assertEqual(sum(selected(i) for i in ids), 114 if extended else 10)
            self.assertTrue(set(range(20 if not extended else 100)).issubset(ids))
            signed = {i % 10 for i in ids if selected(i)}
            self.assertEqual(signed, set(range(len(generated.FAMILIES))))
        self.assertEqual(indices(False, "999"), [999])
        for i in range(100, 110):
            doc = generate(340, i)
            replay = generate(340, i)
            self.assertEqual(xml(doc), xml(replay))
            self.assertNotEqual(snapshot(doc), snapshot(generate(1, i)))
            self.assertEqual([xml(m.doc) for m in mutations(self.schema, doc, 340, i)],
                             [xml(m.doc) for m in mutations(self.schema, replay, 340, i)])

    def test_generated_xsd_pairs(self):
        for seed in (340, 1, 20261229):
            seen = Counter()
            for index in indices(False):
                if index < 100:
                    continue
                with self.subTest(seed=seed, index=index):
                    doc = generate(seed, index)
                    original = xml(doc)
                    self.assertTrue(self.xsd.validate_tree(doc).is_valid)
                    positive, negative = mutations(self.schema, doc, seed, index)
                    self.assertTrue(positive.valid)
                    self.assertFalse(negative.valid)
                    self.assertEqual(xml(doc), original)
                    for edit in (positive, negative):
                        seen[edit.operator] += 1
                        self.assertIn(edit.state, self.schema.nodes)
                        self.assertEqual(len(doc.xpath(edit.path, namespaces=doc.nsmap)), 1)
                        self.assertNotEqual(xml(edit.doc), original)
                        self.assertEqual(self.xsd.validate_tree(edit.doc).is_valid, edit.valid, edit)
            self.assertEqual(set(seen), {"in-range", "out-of-range", "omit-optional", "omit-required",
                                         "repeat", "duplicate-singleton", "reverse-order",
                                         "valid-id", "invalid-id", "valid-item", "invalid-item"})

    def test_nested_measurement_loss_detected_even_when_all_writers_agree(self):
        doc = generate(340, 109)

        def drop(*args):
            changed = generate(340, 109)
            label = changed.find(".//" + SI + "label")
            label.getparent().remove(label)
            self.assertTrue(self.xsd.validate_tree(changed).is_valid)
            return {"109": {"xml": xml(changed)}}

        for writer in MODELS:
            path = writer + "/xml/fields"
            verdict, _ = compare(drop, self.xsd, {"109": doc}, {"109": True}, only=path)
            self.assertIs(verdict["109"][path], False)

    def test_reduction_preserves_matrix_axes(self):
        doc = generate(340, 103)
        reduced = next(smaller(doc))
        self.assertTrue(self.xsd.validate_tree(reduced).is_valid)
        for column in ("valueMagnitude", "valuePhase", "dateTime", "label"):
            self.assertEqual(len(reduced.findtext(".//" + SI + column + "XMLList").split()), 1)
        matrix = ".//" + SI + "covarianceMatrixXMLList"
        self.assertEqual(xml(doc.find(matrix)), xml(reduced.find(matrix)))

    def test_signed_controls_only_change_the_target_bytes(self):
        doc = generate(340, 100)
        payload = doc.findtext(".//" + DCC + "uniqueIdentifier").encode()
        raw = cbor2.dumps(cbor2.CBORTag(98, [b"", {}, payload, [[b"", {}, b"signature"]]]))
        edits = variants("cose", raw.hex(), doc, payload.hex(), self.xsd)
        self.assertEqual(bytes.fromhex(edits["changed-payload"]), raw.replace(payload, b"X" + payload[1:]))
        self.assertEqual(bytes.fromhex(edits["changed-signature"]), raw[:-1] + bytes([raw[-1] ^ 1]))
        with self.assertRaises(ValueError):
            variants("cose", raw.hex(), doc, "ff", self.xsd)
