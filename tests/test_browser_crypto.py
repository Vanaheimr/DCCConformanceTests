"""Browser key exchange, coverage, proof handling and timing invariants."""
import json
import unittest
from collections import defaultdict
from unittest.mock import patch

from tools import benchmark_history, browser_crypto as browser
from suite.crypto import signatures as sig


def sample():
    stages = {name: [dict(ns=4_000_000, calls=4), dict(ns=6_000_000, calls=2)] for name in browser.native.STAGES}
    proofs = [dict(exporter=left, importer=right, rejected=5, keys=[left + "-spki"],
                   xml="signed-xml", cose="signed-cose")
              for left, right in (browser.PEERS, browser.PEERS[::-1])]
    return dict(profile="ed25519", version="1.0", timings=dict.fromkeys(browser.PEERS, stages), proofs=proofs)


def validate(response, batches=None):
    if batches is None:
        batches = defaultdict(dict)
    return browser.validate(response, "firefox", "ed25519", 2, "original", None, batches)


class BrowserCryptoTests(unittest.TestCase):
    def test_every_component_has_an_incompatible_identifier(self):
        for extended, expected in ((False, 126), (True, 564)):
            profiles = browser.native.profiles(extended)
            self.assertEqual(len(profiles)*len(browser.ENGINES)*len(browser.PEERS), expected)
            for profile in profiles:
                for part in profile.split("+"):
                    other = browser.different_profile(part)
                    self.assertNotEqual(part, other)
                    self.assertIn(other, browser.native.profiles(True))
                    if part in sig.RSA:
                        self.assertNotIn(other, sig.RSA)

    def test_batches_and_coarse_clocks(self):
        row = browser.summarize(sample()["timings"]["DCC.RS"]["generate"], 2)
        self.assertEqual(row["samplesNs"], [1_000_000, 3_000_000])
        self.assertEqual(row["medianNs"], 2_000_000)
        for case in [[], [dict(ns=0, calls=2)], [dict(ns=1, calls=True)], [dict(ns=1.5, calls=1)],
                     [dict(ns=10, calls=0)], [dict(ns=10, calls=129)], [dict(ns=10, calls=1, password="redact")]]:
            with self.assertRaises(ValueError):
                browser.summarize(case, 1)

    @patch.object(browser.native, "public_proofs", return_value={"--verify": "xml", "--mcbor-verify": "cose"})
    def test_both_proofs_and_matched_history(self, check):
        batches = defaultdict(dict)
        rows = validate(sample(), batches)
        self.assertEqual(check.call_count, 2)
        self.assertEqual(set(batches), {(sig.RUST, "--verify"), (sig.RUST, "--mcbor-verify")})
        self.assertTrue(all(len(requests) == 2 for requests in batches.values()))
        self.assertEqual({row["importer"] for row in rows}, set(browser.PEERS))
        for value in ("-spki", "signed-xml", "signed-cose"):
            self.assertNotIn(value, json.dumps(rows))
        env = dict(system="Linux", machine="x86_64", logicalCpus=2, node="v26", dotnetSdk="11", rustc="rustc 1.98")
        report = dict(rows=rows, version=1, environment=env, warmup=0, samples=2, profiles=["ed25519"],
                      engines=["firefox"], crossChecks=4, iterations=1000, inputSha256="xml", payloadSha256="cbor")
        points = benchmark_history.series("browser-crypto", report)["points"]
        self.assertEqual(len(points), 14)
        self.assertTrue(all(name.startswith("firefox / ") and name.endswith("medianNs") for name in points))
        self.assertNotEqual(points, benchmark_history.series("browser-crypto", report | dict(iterations=2000))["points"])
        for bad in (dict(rows=rows[:1]), dict(crossChecks=3), dict(rows=rows + rows)):
            with self.assertRaises(ValueError):
                browser.markdown(report | bad)

    @patch.object(browser.native, "public_proofs", return_value={})
    def test_reject_incomplete_or_sensitive_responses(self, check):
        for change in (dict(importer="DCC.RS"), dict(rejected=4), dict(pem="sensitive"),
                       dict(keys=["DCC.TS-spki"])):
            response = sample()
            response["proofs"][0].update(change)
            with self.assertRaises(ValueError):
                validate(response)
        for change in (dict(profile="ed448"), dict(proofs=[]), dict(timings={}), dict(password="secret")):
            with self.assertRaises(ValueError):
                validate(sample() | change)
        del_stage = sample()
        del del_stage["timings"]["DCC.TS"]["import"]
        with self.assertRaises(ValueError):
            validate(del_stage)

    @patch.object(browser.subprocess, "Popen")
    def test_runner_error_is_redacted(self, launch):
        proc = launch.return_value.__enter__.return_value
        proc.stdout.readline.return_value = b'{"failed":"password=secret"}'
        with self.assertRaises(RuntimeError) as caught:
            browser.benchmark(["webkit"], ["ed25519"], 0, 1)
        self.assertNotIn("secret", str(caught.exception))
        self.assertIn("webkit/ed25519", str(caught.exception))
        self.assertTrue(caught.exception.__suppress_context__)
