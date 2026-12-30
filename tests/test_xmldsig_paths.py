"""Independent XMLDSig transport, certificate and signature checks."""
import unittest
from base64 import b64decode

import cbor2
from cryptography import x509
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from lxml import etree as ET

from suite import cli as conformance
from suite import golden
from suite.crypto.signatures import DS
from vectors import xmldsig_paths
from suite.schema.xsd_paths import Schema, snapshot


class XmlSignaturePathsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.validator = conformance.validator()
        cls.sources = dict(xmldsig_paths.fixtures())
        manifest = golden.load_manifest()
        cls.docs = {d["id"].removeprefix("xmldsig-"): d for d in manifest["documents"]
                    if d["id"].startswith("xmldsig-")}
        ed = next(c for c in manifest["cose"] if c["profile"] == "ed25519")
        cls.key = serialization.load_der_public_key(b64decode(ed["signatures"][0]["spki"]))

    def test_graph_without_frozen_copies(self):
        graph = Schema(conformance.PTB, conformance.NET)
        expected = {(state, edge) for state, fields in graph.nodes.items()
                    if state.startswith("ds:") for edge in fields}
        self.assertEqual(len(expected), 68)
        reached = set()
        for name, xml in self.sources.items():
            root = ET.fromstring(xml.encode())
            self.assertTrue(self.validator.validate_tree(root).is_valid, name)
            reached.update((state, edge) for _, state, edge in graph.trace(root) if state.startswith("ds:"))
        self.assertEqual(reached, expected)

    def test_verbatim_blocks_and_verdicts(self):
        self.assertEqual(len(self.sources), 11)
        self.assertEqual(self.sources.keys(), self.docs.keys())
        payload = cbor2.loads((golden.ROOT / "voltage/certificate.cbor").read_bytes())
        voltage = (golden.ROOT / "voltage/canonical.xml").read_bytes()
        for name, xml in self.sources.items():
            with self.subTest(case=name):
                row = self.docs[name]
                for kind in ("input", "canonical"):
                    self.assertEqual((golden.ROOT / row[kind]).read_bytes(), xml.encode())
                # Reconstruct the complete binary map from the unsigned fixture and raw signature.
                block = xml[xml.index("<Signature "):xml.index("</Signature>") + len("</Signature>")]
                self.assertEqual(xml.replace(block, "").encode(), voltage)
                expected = dict(payload, xmlSignatures=[block])
                wire = (golden.ROOT / row["mcbor"]).read_bytes()
                self.assertEqual(wire, golden.SELF_DESCRIBED + golden.encode(expected))
                self.assertEqual(list(cbor2.loads(wire)["xmlSignatures"]), [block])
                info, value = golden.xml_signature(xml.encode())
                self.assertEqual((golden.ROOT / row["signedInfo"]).read_bytes(), info)
                if name in ("references", "methods"):
                    self.assertIs(row["signatureValid"], False)
                    with self.assertRaises(InvalidSignature):
                        self.key.verify(value, info)
                else:
                    self.assertIs(row["signatureValid"], True)
                    self.key.verify(value, info)

    def test_key_and_certificate_fields(self):
        def data(element, field):
            return b64decode(element.findtext(DS + field), validate=True)

        root = ET.fromstring(self.sources["rsa"].encode())
        rsa_value = root.find(".//" + DS + "RSAKeyValue")
        modulus = int.from_bytes(data(rsa_value, "Modulus"))
        exponent = int.from_bytes(data(rsa_value, "Exponent"))
        self.assertEqual(exponent, 65537)
        self.assertEqual(rsa.RSAPublicNumbers(exponent, modulus).public_key().key_size, 2048)

        root = ET.fromstring(self.sources["x509"].encode())
        record = root.find(".//" + DS + "X509Data")
        cert = x509.load_der_x509_certificate(data(record, "X509Certificate"))
        crl = x509.load_der_x509_crl(data(record, "X509CRL"))
        self.key.verify(cert.signature, cert.tbs_certificate_bytes)
        self.key.verify(crl.signature, crl.tbs_certlist_bytes)
        self.assertEqual(cert.public_key().public_bytes_raw(), self.key.public_bytes_raw())
        self.assertEqual(crl.issuer, cert.issuer)
        self.assertEqual(cert.subject.rfc4514_string(), record.findtext(DS + "X509SubjectName"))
        issuer = record.find(DS + "X509IssuerSerial")
        self.assertEqual(cert.issuer.rfc4514_string(), issuer.findtext(DS + "X509IssuerName"))
        self.assertEqual(cert.serial_number, 9007199254740993)
        self.assertEqual(str(cert.serial_number), issuer.findtext(DS + "X509SerialNumber"))
        self.assertEqual(data(record, "X509SKI"), x509.SubjectKeyIdentifier.from_public_key(self.key).digest)
        retrieval = ET.fromstring(self.sources["retrieval"].encode()).find(DS + "Signature")
        target = retrieval.find(".//" + DS + "RetrievalMethod").get("URI")
        self.assertEqual(target, "#" + retrieval.find(DS + "Object").get("Id"))
        self.assertEqual(data(retrieval, "Object"), data(record, "X509Certificate"))

    def test_object_mixed_content_and_target(self):
        sig = ET.fromstring(self.sources["objects"].encode()).find(DS + "Signature")
        first, second = sig.findall(DS + "Object")
        self.assertEqual((first.text, first[0].tag, first[0].text, first[0].tail),
                         ("before", "{urn:dcc:test}note", "Größe", "after"))
        self.assertEqual(second.find(".//" + DS + "SignatureProperty").get("Target"), "#" + sig.get("Id"))
        before = snapshot(sig)
        first[0].tail = None
        self.assertNotEqual(snapshot(sig), before)

    def test_structural_mutations(self):
        mutations = list(xmldsig_paths.invalid_cases())
        self.assertEqual(len(mutations), 28)
        self.assertEqual(len(dict(mutations)), len(mutations))
        for name, doc in mutations:
            with self.subTest(case=name):
                self.assertFalse(self.validator.validate_tree(doc).is_valid)
