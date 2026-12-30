"""Check the evidence matrix without invoking either signature provider."""
import unittest

import cbor2

from suite.crypto.verification_suite import scenarios, without_embedded_key


class VerificationVectors(unittest.TestCase):
    def setUp(self):
        self.xml = "<measurementResults>800.00</measurementResults><KeyInfo>public</KeyInfo>"
        self.body = [b"protected", {}, b"payload", [[b"signer", {"spki": b"public"}, b"signature"]]]
        self.cose = cbor2.dumps(cbor2.CBORTag(98, self.body)).hex()

    def test_removing_embedded_key_preserves_signed_bytes(self):
        self.assertEqual(without_embedded_key("xml", self.xml), "<measurementResults>800.00</measurementResults>")
        for prefix in ("", "d9d9f7"):
            bare = without_embedded_key("cose", prefix + self.cose)
            self.assertEqual(bare.startswith("d9d9f7"), bool(prefix))
            expected = [*self.body[:3], [[b"signer", {}, b"signature"]]]
            self.assertEqual(bare, prefix + cbor2.dumps(cbor2.CBORTag(98, expected)).hex())

    def test_matrix_requires_independent_evidence(self):
        signed = dict(xml=self.xml, hex=self.cose, keys=["first"])
        other = dict(signed, keys=["second"])
        for fmt in ("xml", "cose"):
            rows = list(scenarios(fmt, signed, other, other, other, "unsigned"))
            self.assertEqual(len(rows), 21)
            cases = {name: result for name, _, result in rows}
            self.assertEqual(len(cases), len(rows))
            self.assertEqual({name for name, row in cases.items() if row["accepted"]},
                             {"trusted", "second-key", "external-only", "warning", "cosigned"})
            self.assertTrue(cases["embedded"]["allValid"])
            self.assertFalse(cases["embedded"]["authenticated"])
            self.assertTrue(cases["wrong-uncertainty"]["authenticated"])
            self.assertEqual(cases["two-failures"]["policyStatus"], "invalid")
            self.assertEqual(cases["two-failures"]["domainValidity"], "invalid")
            self.assertEqual(cases["partial-trust"]["signers"],
                             [{"integrity": "valid", "key": 0}, {"integrity": "invalid", "key": None}])
            self.assertFalse(cases["partial-trust"]["authenticated"])
            for name, row in cases.items():
                with self.subTest(format=fmt, name=name):
                    self.assertEqual(len(row), 12)
                    self.assertEqual(row["accepted"], row["integrity"] == "valid" and
                                     row["keyTrust"] == "trusted" and row["policyStatus"] == "valid" and
                                     row["schema"] == row["schematron"] == "valid")
