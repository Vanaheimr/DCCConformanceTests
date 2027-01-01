"""Benchmark evidence, independent public proofs and report boundaries."""
import base64
import json
import unittest
from unittest.mock import patch

from lxml import etree as ET

from suite import golden
from suite.cli import content, validator
from suite.crypto import composite, signatures as sig
from tools import crypto_benchmarks as bench


def capabilities():
    return {name: dict(dotnet=name in composite.CORE, portable=True, adapter=True, slh=False)
            for name in composite.REGISTRY}


def sample():
    manifest = json.loads((golden.ROOT / "manifest.json").read_text(encoding="utf-8"))
    example = next(p for p in manifest["cose"] if p["profile"] == "ed25519")
    return dict(times={name: [1000, 3000, 2000] for name in bench.STAGES},
                keys=[example["signatures"][0]["spki"]],
                xml=(golden.ROOT / "signed-ed25519/input.xml").read_text(encoding="utf-8"),
                cose=base64.b64encode((golden.ROOT / example["message"]).read_bytes()).decode())


class CryptoBenchmarks(unittest.TestCase):
    def test_all_profiles_orders_and_dotnet_fallback(self):
        full, ci = bench.profiles(True), bench.profiles(False)
        self.assertEqual(len(full), 94)
        self.assertEqual(set(full), set(sig.all_profiles()))
        self.assertEqual(len(ci), 21)
        self.assertEqual(sum("+" in name for name in full), 35)
        self.assertTrue(set(ci) < set(full))
        self.assertEqual(set(bench.STAGES), {"generate", "import", "export", "xmlSign",
                                             "xmlVerify", "coseSign", "coseVerify"})
        providers = capabilities()
        for profile in full:
            portable = ((profile in composite.REGISTRY and profile not in composite.CORE)
                        or profile in sig.SLH or profile in sig.HASH_SLH)
            peer = bench.provider(profile, providers)
            self.assertEqual(peer, sig.PORTABLE if portable else sig.NET)
            self.assertEqual("--portable" in bench.command(peer), portable)
        for support in providers.values():
            support.update(slh=True, dotnet=True)
        self.assertTrue(all(bench.provider(p, providers) == sig.NET for p in full))

    def test_proof_must_match_source_keys_and_profile(self):
        original = content(ET.fromstring((bench.VOLTAGE / "canonical.xml").read_bytes()))
        xsd = validator()
        example = sample()
        proofs = bench.public_proofs("ed25519", example, original, xsd)
        self.assertEqual(set(proofs), {"--verify", "--mcbor-verify"})
        for changes in (dict(keys=["AQID"]), dict(keys=[]), dict(pem="sensitive"),
                        dict(xml=example["xml"].replace("800.00", "800.01")),
                        dict(cose=base64.b64encode(base64.b64decode(example["cose"]) + b"\x00"))):
            with self.assertRaises(ValueError):
                bench.public_proofs("ed25519", example | changes, original, xsd)
        with self.assertRaises(ValueError):
            bench.public_proofs("p256", example, original, xsd)

    def test_all_six_directions_both_formats_and_no_evidence_in_reports(self):
        seen = set()
        example = sample()

        def run(peer, batch, mode):
            if mode == "--providers":
                return capabilities()
            for label, request in batch.items():
                sender, profile = label.split("/")
                self.assertEqual(json.loads(request)["profile"], profile)
                seen.add((sender, peer, mode))
            return {k: dict(valid=True, authenticated=True) for k in batch}

        with (patch.object(bench, "run", run),
              patch.object(bench, "measure", return_value=(example, [(1, 2), (3, 4)]))):
            rows, count = bench.benchmark(["ed25519"], 1, 3)
        self.assertEqual(count, 12)
        self.assertEqual(seen, {(a, b, mode) for a in bench.PEERS for b in bench.PEERS
                                if a != b for mode in ("--verify", "--mcbor-verify")})
        report = dict(rows=rows, profiles=["ed25519"], crossChecks=count, warmup=1, samples=3)
        self.assertIn("ed25519", bench.markdown(report))
        self.assertNotIn(example["keys"][0], json.dumps(report))
        self.assertNotIn(example["cose"], json.dumps(report))
        self.assertNotIn("SignatureValue", json.dumps(report))
        with self.assertRaises(ValueError):
            bench.markdown(report | dict(rows=rows[:-1]))

    def test_runner_errors_are_redacted(self):
        with (patch.object(bench, "run", return_value=capabilities()),
              patch.object(bench, "measure", side_effect=ValueError("sensitive")),
              self.assertRaises(RuntimeError) as failure):
            bench.benchmark(["p256"], 1, 3)
        self.assertIn("p256", str(failure.exception))
        self.assertNotIn("sensitive", str(failure.exception))
        self.assertTrue(failure.exception.__suppress_context__)

    def test_cross_verification_must_authenticate(self):
        batches = {("DCC.TS", "--verify"): {"sample": "{}"}}
        for result in ({}, dict(valid=True, authenticated=False), dict(valid=False, authenticated=True)):
            with self.assertRaises(ValueError):
                bench.cross_check(batches, lambda *_: {"sample": result})
