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
