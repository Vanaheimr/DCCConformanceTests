"""Reference checks independent of both DCC implementations."""
import base64
import shutil
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

import cbor2
from cryptography.hazmat.primitives import serialization
from lxml import etree as ET

from suite import golden
from suite.schema.xsd_paths import snapshot
from suite.cli import projection


def voltage_model():
    """Hand-built mCBOR-DCC v1 projection of the multilingual DC voltage example."""
    def name(value):
        return {"contents": [{"value": value}]}

    def contact(label, city):
        return {"name": name(label), "location": {"fields": [{"kind": "city", "value": city}]}}

    reading = cbor2.CBORTag(44252, (Decimal("800.00"), 5))
    data = {"items": [{"itemKind": "quantity", "quantity": {"value": reading}}]}
    result = {"name": name("Indication"), "data": data}
    item = {"id": "meter", "name": name("DC meter"),
            "identifications": [{"value": "DC-000042", "issuer": "manufacturer"}]}
    return {
        "format": "mCBOR-DCC", "formatVersion": 1, "schemaVersion": "3.4.0-rc.4",
        "reportTitle": {"contents": [{"lang": "de", "value": "Kalibrierschein"},
                                     {"lang": "en", "value": "Calibration certificate"}]},
        "administrativeData": {
            "items": {"items": [item]},
            "coreData": {
                "uniqueIdentifier": "DCC-TEST-2024-0029",
                "beginPerformanceDate": "2024-02-29", "endPerformanceDate": "2024-03-01",
                "performanceLocation": {"value": "laboratory"}, "countryCodeISO3166_1": "DE",
                "usedLangCodeISO639_1": ["de", "en"], "mandatoryLangCodeISO639_1": ["de"],
            },
            "customer": contact("Test & Calibration", "Köln"),
            "dccSoftware": [{"name": name("Vanaheimr DCC Conformance"), "release": "1.0"}],
            "respPersons": [{"person": {"name": name("Test Engineer")}}],
            "calibrationLaboratory": {"contact": contact("Labor für Messtechnik", "Jena")},
        },
        "measurementResults": {"measurementResults": [{"name": name("DC calibration"), "results": [result]}]},
    }


class GoldenTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manifest = golden.load_manifest()
        cls.docs = {d["id"]: d for d in cls.manifest["documents"]}
        cls.cose = {c["profile"]: c for c in cls.manifest["cose"]}
        cls.payload = (golden.ROOT / cls.docs["voltage"]["mcbor"]).read_bytes()

    def test_inventory_and_checksums(self):
        self.assertEqual(len(self.docs), 111)
        self.assertEqual(set(self.cose), {"ed25519", "p256", "ml-dsa-65", "p256+ml-dsa-65",
                                          "mldsa65-ecdsa-p256-sha512"})
        self.assertEqual(len(self.manifest["files"]), 347)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "copy"
            shutil.copytree(golden.ROOT, root)
            path = root / self.docs["voltage"]["canonical"]
            path.write_bytes(path.read_bytes().replace(b"800.00", b"800.01"))
            with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                golden.load_manifest(root)

    def test_source_and_canonical_content(self):
        for name, row in self.docs.items():
            with self.subTest(name=name):
                a, b = [(golden.ROOT / row[key]).read_bytes() for key in ("input", "canonical")]
                self.assertTrue(b.startswith(b'<?xml version="1.0" encoding="UTF-8"?><dcc:digitalCalibrationCertificate '))
                self.assertEqual(snapshot(ET.fromstring(a)), snapshot(ET.fromstring(b)))
                self.assertEqual(projection(ET.fromstring(a)), projection(ET.fromstring(b)))
                wire = (golden.ROOT / row["mcbor"]).read_bytes()
                self.assertEqual(wire, golden.SELF_DESCRIBED + golden.encode(cbor2.loads(wire)))

    def test_dsi_region_and_list_bytes(self):
        def reading(key):
            row = self.docs["dsi-" + key]
            root = cbor2.loads((golden.ROOT / row["mcbor"]).read_bytes())
            result = root["measurementResults"]["measurementResults"][0]["results"][0]
            return result["data"]["items"][0]["quantity"]["value"]

        for shape in ("ellipsoidal", "rectangular"):
            def region(owner):
                return reading("legacy-" + owner + "-" + shape)

            shared = region("shared")["children"][0]
            self.assertTrue(all("bivariateUncertainty" not in row for row in shared["items"]))
            for size, data in (
                (2, region("complex")["bivariateUncertainty"]),
                (2, region("columns")["multivariateUncertainty"]),
                (2, region("real-list")["children"][0]["multivariateUncertainty"]),
                (2, shared["listBivariateUncertainty"]),
                (2, region("row")["children"][0]["items"][1]["bivariateUncertainty"]),
                (4, region("joint")["children"][0]["multivariateUncertainty"]),
            ):
                self.assertEqual((data["kind"], data["regionKind"]), ("legacyRegion", shape))
                self.assertNotIn("degreesOfFreedom", data)
                self.assertEqual(str(data["coverageFactor"]), "2.00")
                matrix = data["covarianceMatrix"]
                self.assertEqual([len(col) for col in matrix], [size] * size)
                for i, col in enumerate(matrix):
                    for j, cell in enumerate(col):
                        expected = ("0.0400" if i % 2 == 0 else "0.0900") if i == j else "-0.0100"
                        self.assertEqual(str(cell["value"]), expected)
                        self.assertEqual(cell["unit"], r"\volt\tothe{2}")

        self.assertEqual(reading("complex-sidf-polar")["bivariateUncertainty"]["kind"], "regionMU")
        self.assertEqual(str(reading("constant-legacy")["uncertainty"]), "0.00500")
        constants = reading("constants-correlated-qudt")["representations"]
        self.assertEqual(list(constants[0]["correlations"]["correlatedQuantityIds"]), ["u1", "u2"])
        self.assertEqual([str(v) for v in constants[0]["correlations"]["values"]], ["0.250", "-0.10"])
        rows = reading("row-spellings")["children"][0]["items"]
        self.assertEqual(rows[1]["measurementUncertaintyUnivaraite"]["kind"], "expandedMU")
        self.assertNotIn("uncertainty", rows[1])
        self.assertEqual([rows[i]["uncertainty"]["kind"] for i in (0, 2, 3)],
                         ["standardMU", "expandedUnc", "coverageInterval"])
        for kind in ("expandedUnc", "coverageInterval"):
            shared = reading("listUnivariateUnc-" + kind)["children"][0]
            self.assertEqual(shared["listsignificantDigit"], 4)
            self.assertEqual(shared["listUnivariateUnc"]["kind"], kind)
            self.assertNotIn("listUnivariateUncertainty", shared)
            self.assertNotIn("listSignificantDigit", shared)

    def test_uncertainty_wire_semantics(self):
        def reading(key):
            root = cbor2.loads((golden.ROOT / self.docs[key]["mcbor"]).read_bytes())
            result = root["measurementResults"]["measurementResults"][0]["results"][0]
            return result["data"]["items"][0]["quantity"]["value"]

        for key, kind in [("legacy", "expandedUnc"), ("legacy-interval", "coverageInterval")]:
            self.assertEqual(reading(key + "-scalar")["uncertainty"]["kind"], kind)
            rows = reading(key + "-list")["univariateUncertainties"]
            self.assertEqual([r["kind"] for r in rows], [kind] * 3)
        for family, kind in [("legacy", "expandedUnc"), ("legacy-interval", "coverageInterval"),
                             ("standard", "standardMU"), ("expanded", "expandedMU"),
                             ("interval", "coverageIntervalMU")]:
            with self.subTest(family=family):
                rows = reading(family + "-mixed")["univariateUncertainties"]
                self.assertEqual([r["kind"] for r in rows], [kind] * 3)
                field = "valueExpandedMU" if kind.startswith("expanded") else "valueStandardMU"
                self.assertEqual([str(r[field]) for r in rows], ["0.100"] * 3)
                self.assertEqual([r["distribution"] for r in rows], ["normal", "rectangular", "triangular"])
                if not family.startswith("legacy"):
                    self.assertEqual([str(r["distributionParameter1"]) for r in rows], ["0.01", "0.020", "0.03"])
                    self.assertEqual([str(r["distributionParameter2"]) for r in rows], ["0.400"] * 3)
                    self.assertEqual([r["degreesOfFreedom"] for r in rows], [10, float("inf"), 12])
        rows = reading("mixed-factors")["univariateUncertainties"]
        self.assertEqual([r["coverageFactor"] for r in rows], [2, 3, 4])
        self.assertNotIn("coverageProbability", rows[1])
        for key, minima in [("interval-shared", ["0.9", "1.9", "2.9"]), ("shared-intervalMin", ["0.9"] * 3)]:
            rows = reading(key)["univariateUncertainties"]
            self.assertEqual([str(r["intervalMin"]) for r in rows], minima)

    def test_independent_voltage_bytes_and_aliases(self):
        raw = (golden.ROOT / self.docs["voltage"]["input"]).read_bytes()
        doc = ET.fromstring(raw, ET.XMLParser(remove_blank_text=True))
        xml = b'<?xml version="1.0" encoding="UTF-8"?>' + ET.tostring(doc, encoding="utf-8")
        self.assertEqual(self.payload, golden.SELF_DESCRIBED + golden.encode(voltage_model()))
        for name in ("voltage", "prefix-aliases", "prefix-default"):
            self.assertEqual((golden.ROOT / self.docs[name]["canonical"]).read_bytes(), xml)
            self.assertEqual((golden.ROOT / self.docs[name]["mcbor"]).read_bytes(), self.payload)

    def test_offset_path_scale_and_truncation(self):
        model = voltage_model()
        quantity = model["measurementResults"]["measurementResults"][0]["results"][0]["data"]["items"][0]["quantity"]
        quantity["value"] = cbor2.CBORTag(44252, (Decimal("800.0"), 5))
        other = golden.SELF_DESCRIBED + golden.encode(model)
        self.assertIn("items[0].quantity.value", golden.difference(self.payload, other))
        self.assertIn("EOF", golden.difference(self.payload, self.payload[:-1]))
        self.assertIn("byte 2 ", golden.difference("µX".encode(), "µY".encode(), xml=True))
        self.assertEqual(golden.difference(self.payload, self.payload), "")

    def test_envelopes_and_signed_inputs(self):
        for profile, row in self.cose.items():
            with self.subTest(profile=profile):
                fields = golden.check_envelope(row, self.payload)
                self.assertEqual(len(fields), 2 + 2 * len(profile.split("+")))
                with self.assertRaises(ValueError):
                    golden.check_envelope(row, self.payload[:-1])
                with self.assertRaises(ValueError):
                    golden.check_envelope(row | {"externalAAD": "01"}, self.payload)
                with self.assertRaises(ValueError):
                    golden.cose_fields((golden.ROOT / row["message"]).read_bytes() + b"\x00")

    def test_reproduce_ed25519_without_dcc(self):
        row = self.cose["ed25519"]
        key = serialization.load_der_private_key(bytes.fromhex(golden.fixture_pkcs8(row["testSeedLabel"])), password=None)
        spki = key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
        self.assertEqual(spki, base64.b64decode(row["signatures"][0]["spki"]))
        body = golden.encode({3: "application/vnd.ptb.dcc+cbor"})
        protected = golden.encode({1: -8})
        data = golden.encode(["Signature", body, protected, b"", self.payload])
        signatures = [[protected, {"spki": spki}, key.sign(data)]]
        raw = golden.encode(cbor2.CBORTag(98, [body, {}, self.payload, signatures]))
        self.assertEqual(raw, (golden.ROOT / row["message"]).read_bytes())
        signed = self.docs["signed-ed25519"]
        xml = (golden.ROOT / signed["canonical"]).read_bytes()
        info, signature = golden.xml_signature(xml)
        self.assertEqual(info, (golden.ROOT / signed["signedInfo"]).read_bytes())
        self.assertEqual(key.sign(info), signature)
        with self.assertRaisesRegex(ValueError, "digest mismatch"):
            golden.xml_signature(xml.replace(b"800.00", b"800.01"))
