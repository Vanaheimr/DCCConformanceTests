"""Independent resource accounting and coverage checks without library subprocesses."""
import json
import unittest

import cbor2

from suite.resource_suite import cbor_cost, scenarios, xml_cost
from suite.crypto.signatures import LIBRARY, NET, RUST


class ResourceCases(unittest.TestCase):
    def test_xml_source_units_and_namespace_declarations(self):
        text = '<r xmlns="urn:t" x="1">\r\n<a>🧪</a><a/></r>'
        self.assertEqual(xml_cost(text), dict(maxInputLength=len(text) + 1, maxElements=3, maxXmlDepth=2,
                                              maxAttributesPerElement=2))

    def test_cbor_counts_tags_map_keys_and_encoded_strings(self):
        data = cbor2.dumps(cbor2.CBORTag(55799, {"k": ["µ", b"a", 12345678]}))
        self.assertEqual(cbor_cost(data), dict(maxInputBytes=len(data), maxCborDepth=3,
                                              maxItems=7, maxMapPairs=1, maxArrayItems=3, maxStringBytes=2))
        for bad in (data + b"\x00", data[:-2], b"\x9f\xff"):
            with self.assertRaises(ValueError):
                cbor_cost(bad)

    def test_three_writers_and_all_limit_categories(self):
        payload = cbor2.dumps(cbor2.CBORTag(55799, {"items": [0]}))
        envelope = cbor2.dumps(cbor2.CBORTag(98, [b"body", {}, payload, [[b"header", {}, b"signature"]]]))

        def issue(writer, docs, flag):
            self.assertIn(writer, (NET, LIBRARY, RUST))
            data = {"--sign": dict(xml='<r><Signature xmlns="urn:test"><s/></Signature></r>'),
                    "--mcbor-sign": dict(hex=envelope.hex()),
                    "--mcbor-dcc-encode": dict(hex=payload.hex())}
            return {key: data[flag] for key in docs}

        cases = scenarios(issue)
        self.assertEqual(len(cases), 444)
        self.assertEqual(json.loads(json.dumps(cases)), cases)
        self.assertEqual({row["expected"]["status"] for row in cases.values()},
                         {"ok", "ERR_XML_LIMIT_EXCEEDED", "ERR_MCBOR_LIMIT_EXCEEDED",
                          "ERR_SIGNATURE_LIMIT_EXCEEDED", "ERR_METROLOGY_LIMIT_EXCEEDED"})
        for writer in (NET, LIBRARY, RUST):
            for op in ("binary", "auto", "verifyXml", "verifyCose"):
                self.assertTrue(any(name.startswith(f"{writer}/{op}/") for name in cases))
        for name, row in cases.items():
            if name.endswith("/short"):
                prefix, field, _ = name.rsplit("/", 2)
                exact = cases[f"{prefix}/{field}/exact"]
                spare = cases[f"{prefix}/{field}/spare"]
                self.assertNotEqual(row["expected"]["status"], "ok")
                self.assertEqual(exact["expected"]["status"], "ok")
                self.assertEqual(spare["expected"], exact["expected"])
                self.assertEqual(row["request"][field] + 1, exact["request"][field])
                self.assertEqual(spare["request"][field] - 1, exact["request"][field])
        for name, row in cases.items():
            if "/cosigned/" in name and name.endswith("/exact"):
                self.assertEqual(row["request"][name.split("/")[-2]], 2)
        self.assertEqual(cases["joint/maxValues/short"]["expected"]["calls"], 1)
        self.assertEqual(cases["joint/maxTrials/short"]["expected"]["calls"], 0)
