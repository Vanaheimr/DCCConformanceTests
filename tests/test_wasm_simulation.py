"""Independent acceptance criteria for the in-browser simulation exchange."""
import unittest
from copy import deepcopy

from suite.metrology.wasm_checks import verify
from vectors.monte_carlo import reference
from vectors.joint import reference as joint_reference


class WasmSimulationTests(unittest.TestCase):
    def test_sample_order_and_both_interval_endpoints(self):
        target, _ = reference(dict(samples=["3", "1", "2"], interval="symmetric", probability=".5"))
        oracle = dict(expected=dict(case=target), samples=dict(case=["3", "1", "2"]))
        interval = {k: v for k, v in target.items() if k not in ("trials", "interval")}
        xml = '<realListXMLList xmlns="https://ptb.de/si"><valueXMLList>3 1 2</valueXMLList></realListXMLList>'
        exchange = {}
        for direction in ("Wasm->TS", "TS->Wasm", "NET->Wasm"):
            exchange[direction + "/sample"] = target
            exchange[direction + "/interval"] = interval
        obs = dict(case=dict(result=target, xml=xml, exchange=exchange))
        self.assertEqual(verify("mc", obs, oracle), dict(cases=1, exchanges=6, errors=[]))
        changed = deepcopy(obs)
        changed["case"]["xml"] = xml.replace("3 1 2", "1 2 3")
        self.assertTrue(verify("mc", changed, oracle)["errors"])
        for field in ("lower", "upper"):
            changed = deepcopy(obs)
            changed["case"]["exchange"]["TS->Wasm/interval"][field] = "0"
            self.assertTrue(verify("mc", changed, oracle)["errors"])

    def test_missing_case_wrong_rank_and_lost_region(self):
        target = joint_reference(dict(samples=[["1", "1"], ["2", "2"]], region="ellipsoidal", probability=".95"))
        wire = {k: target[k] for k in ("region", "probability", "k", "covariance", "estimates")}
        oracle = dict(expected=dict(case=target), wire=dict(case=wire))
        exchange = {direction + "/" + fmt: wire for direction in ("Wasm->TS", "TS->Wasm", "NET->Wasm")
                    for fmt in ("compact", "structured")}
        obs = dict(case=dict(result=target, exchange=exchange))
        self.assertEqual(verify("joint", obs, oracle)["errors"], [])
        self.assertTrue(verify("joint", {}, oracle)["errors"])
        self.assertTrue(verify("joint", dict(case=dict(result=dict(target, rank=2), exchange=exchange)), oracle)["errors"])
        del exchange["Wasm->TS/compact"]
        self.assertTrue(verify("joint", obs, oracle)["errors"])


class AssessmentExchangeTests(unittest.TestCase):
    def test_interval_xml_preserves_estimate_and_uncertainty(self):
        from lxml import etree as ET
        from suite.metrology.validation_checks import reading_matches
        from vectors import SI
        from vectors.validation import reference, vectors
        request = next(v for k, v, _ in vectors() if k == "table-2")
        expected = reference(request)
        root = ET.fromstring(r"""<real xmlns="https://ptb.de/si">
          <value>0</value><unit>\volt</unit>
          <measurementUncertaintyUnivariate><coverageIntervalMU>
            <valueStandardMU>2</valueStandardMU><intervalMin>-3.92</intervalMin>
            <intervalMax>3.93</intervalMax><coverageProbability>0.95</coverageProbability>
          </coverageIntervalMU></measurementUncertaintyUnivariate>
        </real>""")
        self.assertTrue(reading_matches(root, "coverageIntervalMU", request, expected))
        for field in ("value", "valueStandardMU"):
            changed = deepcopy(root)
            changed.find(".//" + SI + field).text = "0.1"
            self.assertFalse(reading_matches(changed, "coverageIntervalMU", request, expected))

    def test_comparison_import_cannot_claim_convergence(self):
        from suite.metrology.wasm_checks import verify_assessment
        from vectors.validation import reference, vectors
        request = next(v for k, v, _ in vectors() if k == "table-2")
        target = reference(request)
        exchange = dict.fromkeys(("Wasm->TS", "TS->Wasm", "NET->Wasm"), target)
        actual = dict(result=target, peer=target, exchange=exchange)

        def verify_pair():
            return verify_assessment("validation", {"table-2": actual}, {"table-2": target})

        self.assertEqual(verify_pair()["exchanges"], 3)
        exchange["TS->Wasm"] = dict(target, validated=True)
        self.assertEqual(len(verify_pair()["errors"]), 1)

    def test_peer_disagreement_below_integration_tolerance(self):
        from suite.metrology.wasm_checks import verify_assessment
        result = dict(pc="0.5", pa="0.5", consumer="0.125", producer="0.125")
        peer = dict(result, consumer="0.125000000000000001")
        observations = {"process-quadrants": dict(result=result, peer=peer)}
        report = verify_assessment("conformity", observations, {"process-quadrants": result})
        self.assertEqual(len(report["errors"]), 1)
        self.assertIn("Wasm-vs-TS", report["errors"][0])
