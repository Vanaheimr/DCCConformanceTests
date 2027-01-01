"""Tests for the comparison rules and vector generator, independent of the adapters."""
import base64
import json
import unittest
from copy import deepcopy
from itertools import chain

import cbor2
from lxml import etree as ET

from suite.crypto import composite
from suite.crypto import mcbor_suite, private_cose
from suite.crypto import signatures
from suite.cli import content, dcc_js_input, projection, valid_base64, validator
from vectors import DCC, SI, READINGS, ROOT, baseline, lexical, mutations, shared


def proof_pin(profile):
    return base64.b64encode(profile.encode()).decode("ascii")


def cose_proof(profile, *, alg=None, payload=None, signature=b"signature"):
    if payload is None:
        payload = (private_cose.FIXTURE / "certificate.cbor").read_bytes()
    if alg is None:
        alg = private_cose.ALGORITHMS.get(profile, profile)
    signer = [cbor2.dumps({1: alg}), {"spki": profile.encode()}, signature]
    return cbor2.dumps(cbor2.CBORTag(98, [
        cbor2.dumps({3: "application/vnd.ptb.dcc+cbor"}), {}, payload, [signer]
    ]), canonical=True)


def verify_single_proof(docs):
    canonical = (private_cose.FIXTURE / "canonical.xml").read_text(encoding="utf8")
    return {name: dict(valid=name.endswith(("/pinned", "/embedded")), authenticated=name.endswith("/pinned"),
                       xml=canonical, xmlSigCount=0) for name in docs}


class SuiteTests(unittest.TestCase):
    def test_signature_profiles(self):
        classics = {"p256", "p384", "p521", "ed25519", "ed448"}
        pq = {"ml-dsa-44", "ml-dsa-65", "ml-dsa-87"}
        self.assertEqual(set(signatures.CLASSICAL), classics)
        self.assertEqual(signatures.hybrids(False), ("p256+ml-dsa-65", "ml-dsa-65+p256"))
        pairs = signatures.hybrids(True)
        self.assertEqual(len(pairs), 35)
        self.assertEqual(set(pairs), {f"{a}+{b}" for a in classics | set(signatures.RSA) for b in pq}
                         | set(signatures.REVERSE_HYBRIDS))
        paths = signatures.coverage([], signatures.matrix(True, True, dict.fromkeys(composite.REGISTRY, ["adapter"])))
        self.assertEqual(len(signatures.standalone(False)), 15)
        self.assertEqual(len(signatures.standalone(True)), 41)
        self.assertEqual(len(paths), 94)
        for profile in signatures.SLH:
            self.assertEqual(paths[profile]["expected"], 25)
        for profile in signatures.RSA:
            self.assertEqual(paths[profile]["expected"], 16)
        for profile in classics | pq | set(pairs):
            self.assertEqual(paths[profile], {"passed": 0, "expected": 64 if "+" in profile else 16})
        peers = signatures.matrix(True, True, dict.fromkeys(composite.REGISTRY, ["adapter"]))
        for profile in (*classics, *pq, *pairs, *signatures.RSA):
            self.assertEqual(peers[profile], signatures.SIGNERS)

    def test_nightly_rsa_ml_dsa_duals(self):
        providers = dict.fromkeys(composite.REGISTRY, ["portable"])
        rsa = {name for bits in (256, 384, 512) for name in (f"rsa-sha{bits}", f"sha{bits}-rsa-MGF1")}
        pairs = {f"{name}+ml-dsa-{level}" for name in rsa for level in (44, 65, 87)}
        self.assertEqual(len(pairs), 18)
        for matrix, coverage, readers, expected in (
            (signatures.matrix, signatures.coverage, signatures.SIGNERS, 64),
            (mcbor_suite.mcbor_profiles, mcbor_suite.coverage, (signatures.NET, signatures.LIBRARY, signatures.RUST), 27),
        ):
            compact = matrix(False, True, providers)
            extended = matrix(True, True, providers)
            self.assertTrue(pairs.isdisjoint(compact))
            self.assertEqual({p for p in extended if "+" in p and "rsa" in p}, pairs)
            counts = coverage([], extended)
            for profile in pairs:
                with self.subTest(matrix=matrix.__name__, profile=profile):
                    self.assertEqual(extended[profile], readers)
                    self.assertEqual(counts[profile]["expected"], expected)
                    self.assertEqual(matrix(False, True, providers, profile_filter=profile), {profile: readers})

    def test_rsa_dual_embedded_and_trusted_keys(self):
        ds, ds11 = signatures.DS, signatures.DS11
        root = ET.Element(DCC + "digitalCalibrationCertificate")
        ET.SubElement(root, DCC + "measurementResults").text = "800.00"
        for key in ("rsa", "ml"):
            block = ET.SubElement(root, ds + "Signature")
            ET.SubElement(block, ds + "SignatureValue").text = "AA=="
            info = ET.SubElement(block, ds + "KeyInfo")
            if key == "rsa":
                ET.SubElement(ET.SubElement(info, ds + "KeyValue"), ds + "RSAKeyValue")
            else:
                ET.SubElement(info, ds11 + "DEREncodedKeyValue").text = "ml"
        xml = ET.tostring(root, encoding="unicode")
        signed = {"xml": xml, "keys": ["rsa", "ml"]}
        other = {"keys": ["other-rsa", "other-ml"]}
        cases = {name: (text, keys, embedded, valid) for name, text, keys, _, embedded, valid
                 in signatures.variants("sha384-rsa-MGF1+ml-dsa-65", signed, other)}
        self.assertEqual(cases["rsa-keyvalue"], (xml, [], True, True))
        converted = ET.fromstring(cases["embedded-intact"][0])
        self.assertEqual([k.text for k in converted.iter(ds11 + "DEREncodedKeyValue")], ["rsa", "ml"])
        self.assertEqual(cases["wrong-key-0"], (xml, ["other-rsa", "ml"], False, False))
        self.assertEqual(cases["wrong-key-1"], (xml, ["rsa", "other-ml"], False, False))

    def test_profile_filter(self):
        providers = dict.fromkeys(composite.REGISTRY, ["portable"])
        single = signatures.matrix(False, True, providers, profile_filter="ed448+ml-dsa-87")
        self.assertEqual(list(single), ["ed448+ml-dsa-87"])
        self.assertEqual(single["ed448+ml-dsa-87"], signatures.SIGNERS)
        atomic = signatures.matrix(False, True, providers, atomic_only=True, profile_filter="mldsa87-ed448-shake256")
        self.assertEqual(list(atomic), ["mldsa87-ed448-shake256"])
        with self.assertRaises(ValueError):
            signatures.matrix(False, True, providers, atomic_only=True, profile_filter="p256")
        with self.assertRaises(ValueError):
            signatures.matrix(False, True, providers, profile_filter="unknown-profile")

    def test_missing_pq_provider_keeps_classical_interop(self):
        paths = signatures.coverage([], signatures.matrix(True, False, dict.fromkeys(composite.REGISTRY, ["portable"]), dotnet_slh=False))
        for profile, counts in paths.items():
            paired = profile in (*signatures.CLASSICAL, *signatures.SLH, *composite.REGISTRY, *signatures.RSA)
            self.assertEqual(counts["expected"], 16 if paired else (27 if "+" in profile else 9))

    def test_slh_provider_matrix(self):
        providers = dict.fromkeys(composite.REGISTRY, ["portable"])
        self.assertEqual(len(set(signatures.SLH)), 12)
        for supported, total in ((False, 192), (True, 300)):
            peers = signatures.matrix(True, True, providers, dotnet_slh=supported)
            for profile in signatures.SLH:
                self.assertIn(signatures.PORTABLE, peers[profile])
                self.assertEqual(signatures.NET in peers[profile], supported)
            counts = signatures.coverage([], peers)
            self.assertEqual(sum(counts[p]["expected"] for p in signatures.SLH), total)
            ci = signatures.matrix(False, True, providers, dotnet_slh=supported)
            self.assertEqual(set(ci) & set(signatures.SLH), {"slh-dsa-sha2-128f"})
            expected = signatures.NET if supported else signatures.PORTABLE
            self.assertEqual(ci["slh-dsa-sha2-128f"], (expected, signatures.TS, signatures.LIBRARY, signatures.RUST))

    def test_hash_ml_matrix(self):
        providers = dict.fromkeys(composite.REGISTRY, ["portable"])
        vectors = json.loads((ROOT / "hash-ml-dsa.json").read_text("utf8"))["tests"]
        self.assertEqual(set(vectors), set(signatures.HASH_ML))
        self.assertEqual(set(signatures.HASH_ML.values()), {32, 33, 34})
        for supported in (False, True):
            ci = signatures.matrix(False, supported, providers)
            nightly = signatures.matrix(True, supported, providers)
            for profile in vectors:
                preferred = signatures.NET if supported else signatures.PORTABLE
                self.assertEqual(ci[profile], (preferred, signatures.LIBRARY, signatures.RUST))
                self.assertEqual(nightly[profile], (signatures.NET, signatures.LIBRARY, signatures.RUST, signatures.PORTABLE)
                                 if supported else ci[profile])
            counts = signatures.coverage([], nightly)
            self.assertEqual(sum(counts[p]["expected"] for p in vectors), 48 if supported else 27)

    def test_prehash_spki_lengths(self):
        # Short-form DER for SLH-DSA and long-form DER for ML-DSA.
        self.assertEqual(signatures.prehash_spki(35, bytes(32)).hex(),
                         "3030300b0609608648016503040323032100" + "00" * 32)
        self.assertEqual(signatures.prehash_spki(32, bytes(1312)).hex(),
                         "30820532300b06096086480165030403200382052100" + "00" * 1312)

    def test_hash_slh_matrix(self):
        providers = dict.fromkeys(composite.REGISTRY, ["portable"])
        vectors = json.loads((ROOT / "hash-slh-dsa.json").read_text("utf8"))["tests"]
        self.assertEqual(set(vectors), set(signatures.HASH_SLH))
        self.assertEqual(set(signatures.HASH_SLH.values()), set(range(35, 47)))
        for supported, total in ((False, 108), (True, 192)):
            peers = signatures.matrix(True, True, providers, dotnet_slh=supported)
            counts = signatures.coverage([], peers)
            self.assertEqual(sum(counts[p]["expected"] for p in vectors), total)
            for profile in vectors:
                self.assertIn(signatures.LIBRARY, peers[profile])
                self.assertIn(signatures.PORTABLE, peers[profile])
                self.assertEqual(signatures.NET in peers[profile], supported)
                self.assertNotIn(signatures.TS, peers[profile])
            ci = signatures.matrix(False, True, providers, dotnet_slh=supported)
            self.assertEqual(set(ci) & set(vectors), set(signatures.HASH_CORE))

    def test_private_key_matrix(self):
        providers = dict.fromkeys(composite.REGISTRY, ["portable"])
        for extended, ml, slh, profiles, paths in (
            (False, True, True, 21, 126), (False, False, False, 21, 106),
            (True, False, False, 94, 412), (True, True, False, 94, 576), (True, True, True, 94, 672)
        ):
            peers = signatures.matrix(extended, ml, providers, dotnet_slh=slh)
            pairs = set(signatures.private_key_pairs(peers))
            counts = signatures.private_key_coverage([], peers)
            self.assertEqual(len(counts), profiles)
            self.assertEqual(len(pairs), paths)
            self.assertEqual(sum(row["expected"] for row in counts.values()), paths)
            for profile, writer, reader in pairs:
                self.assertIn((profile, reader, writer), pairs)
                self.assertNotEqual(writer, reader)
                self.assertFalse({writer, reader} <= {signatures.NET, signatures.PORTABLE})
                self.assertNotIn(signatures.TS, (writer, reader))
                self.assertNotIn(signatures.ADAPTER, (writer, reader))
                self.assertIn(profile, (*signatures.standalone(extended), *composite.REGISTRY,
                                        *signatures.hybrids(extended)))
            for profile in counts:
                self.assertIn((profile, signatures.RUST, signatures.LIBRARY), pairs)
                if ml:
                    self.assertGreaterEqual(counts[profile]["expected"], 6)

    def test_classical_and_pure_ml_private_key_pairs(self):
        for profile in (*signatures.CLASSICAL, *signatures.POST_QUANTUM, *signatures.RSA):
            libraries = (signatures.NET, signatures.LIBRARY, signatures.RUST)
            peers = signatures.matrix(False, True, {}, profile_filter=profile)
            self.assertEqual(set(signatures.private_key_pairs(peers)), {
                (profile, a, b) for a in libraries for b in libraries if a != b
            })
            unavailable = signatures.matrix(False, False, {}, profile_filter=profile)
            self.assertEqual(len(list(signatures.private_key_pairs(unavailable))),
                             2 if profile in signatures.POST_QUANTUM else 6)
        for profile in signatures.hybrids(True):
            peers = signatures.matrix(True, True, {}, profile_filter=profile)
            self.assertEqual(len(list(signatures.private_key_pairs(peers))), 6)

    def test_private_key_proof_binds_policy_and_original_spki(self):
        profiles = (*signatures.CLASSICAL, *signatures.RSA, *signatures.POST_QUANTUM)
        peers = {p: signatures.participants(p, True, {}) for p in profiles}
        checks = []

        def check(name, passed, detail):
            checks.append(dict(name=name, passed=passed))

        def run(runner, docs, mode):
            if mode == "--export-key":
                return {p: dict(pem="-----BEGIN ENCRYPTED PRIVATE KEY-----" + p, tag=p, spki=proof_pin(p)) for p in docs}
            if mode == "--import-key":
                return {p: dict(error="rejected") if json.loads(doc)["password"].endswith("-incorrect")
                        or json.loads(doc)["pem"] != "-----BEGIN ENCRYPTED PRIVATE KEY-----" + p
                        else dict(tag=p, spki=proof_pin(p), xml="signed", cose=cose_proof(p).hex())
                        for p, doc in docs.items()}
            if mode == "--mcbor-verify":
                for name, encoded in docs.items():
                    request = json.loads(encoded)
                    p = request["profile"]
                    self.assertEqual(request["keys"], [] if name.endswith("/embedded") else [proof_pin(p)])
                    self.assertEqual(request["policy"], signatures.PQ if p in signatures.POST_QUANTUM else signatures.ALL)
                return verify_single_proof(docs)
            self.assertEqual(mode, "--verify")
            for profile, doc in docs.items():
                policy = signatures.PQ if profile in signatures.POST_QUANTUM else signatures.ALL
                self.assertEqual(json.loads(doc), dict(profile=profile, keys=[proof_pin(profile)], xml="signed", policy=policy))
            return {p: dict(valid=True, authenticated=runner == signatures.LIBRARY) for p in docs}

        signatures.private_key_checks(run, check, "xml", peers)
        rejected = [c for c in checks if "/wrong-" in c["name"]]
        self.assertEqual(len(rejected), 132)
        self.assertTrue(all(c["passed"] for c in rejected))
        self.assertEqual(signatures.private_key_coverage(checks, peers),
                         {p: {"expected": 6, "passed": 2} for p in profiles})

    def test_imported_cose_requires_expected_algorithm_key_and_payload(self):
        self.assertEqual((private_cose.FIXTURE / "input.xml").read_bytes(), (ROOT / "certificate.xml").read_bytes())
        pin = proof_pin("rsa-sha256")
        raw = cose_proof("rsa-sha256", alg=-257)
        payload = (private_cose.FIXTURE / "certificate.cbor").read_bytes()
        part = private_cose.component(raw, "rsa-sha256", pin, payload)
        self.assertEqual(private_cose.envelope([part]), raw)
        body, _, _, signers = cbor2.loads(raw).value
        bad_headers = cbor2.dumps(cbor2.CBORTag(98, [body, [], payload, signers]), canonical=True)
        for bad in (raw + b"\x00", bad_headers, cose_proof("rsa-sha256", alg=-37),
                    cose_proof("different", alg=-257), cose_proof("rsa-sha256", payload=payload[:-1]),
                    cose_proof("rsa-sha256", signature=b""), private_cose.envelope([part, part])):
            with self.assertRaises(ValueError):
                private_cose.component(bad, "rsa-sha256", pin, payload)
        with self.assertRaises(ValueError):
            private_cose.envelope([part, (part[0] + b"\x00", part[1])])

    def test_imported_cose_dual_order_and_isolated_negative_controls(self):
        payload = (private_cose.FIXTURE / "certificate.cbor").read_bytes()
        proofs = {"p256": cose_proof("p256", alg=-7, signature=b"first"),
                  "ml-dsa-65": cose_proof("ml-dsa-65", alg=-49, signature=b"second")}
        pins = {p: proof_pin(p) for p in proofs}
        for names in (list(proofs), list(reversed(proofs))):
            profile = "+".join(names)
            rows = {case: values for case, *values in private_cose.scenarios(profile, proofs, pins, payload)}
            raw = rows["pinned"][0]
            self.assertEqual(rows["pinned"][1:], [profile, [pins[p] for p in names], signatures.HYBRID, True, True])
            self.assertEqual(rows["embedded"], [raw, profile, [], signatures.HYBRID, True, False])
            signers = [cbor2.loads(proofs[p]).value[3][0] for p in names]
            self.assertEqual(list(cbor2.loads(raw).value[3]), signers)
            self.assertEqual(rows["changed-payload"][0], raw.replace(bytes.fromhex("1a00013880"),
                                                                      bytes.fromhex("1a00013881"), 1))
            self.assertNotEqual(rows["changed-payload"][0], raw)
            for i, p in enumerate(names):
                sig = signers[i][-1]
                changed = raw.replace(sig, sig[:-1] + bytes([sig[-1] ^ 1]))
                self.assertEqual(rows[f"changed-signature-{i}"], [changed, *rows["pinned"][1:4], False, None])
                self.assertEqual(rows[f"single-{i}"], [proofs[p], p, [pins[p]], signatures.ALL, True, True])
                self.assertEqual(rows[f"missing-{1-i}"], [proofs[p], p, [pins[p]], signatures.HYBRID, False, None])

    def test_private_key_coverage_requires_both_proofs_in_the_same_direction(self):
        peers = {"p256": (signatures.NET, signatures.RUST)}
        checks = [dict(name=f"private-keys/p256/{writer}-to-{reader}/{suffix}", passed=True)
                  for (_, writer, reader), suffix in zip(signatures.private_key_pairs(peers), ("verified", "cose/verified"))]
        for proof in ("xml", "cose"):
            self.assertEqual(signatures.private_key_coverage(checks, peers, proof=proof)["p256"]["passed"], 1)
        self.assertEqual(signatures.private_key_coverage(checks, peers)["p256"], dict(expected=2, passed=0))

    def test_private_cose_requires_authenticated_recovery_and_redacts_errors(self):
        for changes in (dict(authenticated=False), dict(xml="changed"), dict(xmlSigCount=1), dict(valid=False)):
            checks = {}

            def run(runner, docs, mode):
                self.assertEqual((runner, mode), (signatures.RUST, "--mcbor-verify"))
                results = verify_single_proof(docs)
                for name, result in results.items():
                    if name.endswith("/pinned"):
                        result.update(changes, error="sensitive")
                return results

            def check(name, passed, detail):
                self.assertNotIn("sensitive", detail)
                checks[name] = passed

            private_cose.verify(run, check, signatures.RUST, signatures.NET, ["p256"],
                                {"p256": cose_proof("p256")}, {"p256": proof_pin("p256")})
            self.assertFalse(checks[f"private-keys/p256/{signatures.RUST}-to-{signatures.NET}/cose/verified"])

    def test_dual_proof_preserves_original_signed_bytes_and_order(self):
        left = '<Signature xmlns="urn:test">  first\n</Signature>'
        right = '<Signature xmlns="urn:test">second</Signature>'
        def document(block):
            return '<dcc>800.00' + block + '</dcc>'

        self.assertEqual(signatures.join_private_proofs(document(left), document(right)), document(left + right))
        self.assertEqual(signatures.join_private_proofs(document(right), document(left)), document(right + left))
        with self.assertRaises(ValueError):
            signatures.join_private_proofs(document(left), document(right).replace("800.00", "800.0"))

    def test_negative_import_controls_change_only_one_input(self):
        profile = "mldsa44-ecdsa-p256-sha256"
        request = dict(password="secret", challenge="opaque", xml="certificate",
                       pem="-----BEGIN ENCRYPTED PRIVATE KEY-----\nAQID\n-----END ENCRYPTED PRIVATE KEY-----\r\n")
        seen = []

        def run(reader, docs, mode):
            self.assertEqual(mode, "--import-key")
            self.assertEqual(reader, signatures.RUST)
            target, data = next(iter(docs.items()))
            actual = json.loads(data)
            if target != profile:
                self.assertEqual(request, actual)
                seen.append("profile")
            elif actual["password"] != request["password"]:
                self.assertEqual(actual, dict(request, password="secret-incorrect"))
                seen.append("password")
            else:
                self.assertEqual(actual, dict(request, pem=request["pem"].strip().replace("AQID", "AQI=")))
                seen.append("der")
            return {target: {"error": "rejected"}}

        checks = []
        signatures.private_key_rejections(run, lambda *args: checks.append(args), signatures.NET, signatures.RUST,
                                          {profile: json.dumps(request)})
        self.assertCountEqual(seen, ["password", "profile", "der"])
        self.assertTrue(all(ok for _, ok, _ in checks))
        for value in request.values():
            self.assertNotIn(value, str(checks))

    def test_key_rejection_requires_an_error_without_key_material(self):
        results = []

        def check(name, passed, detail):
            results.append((name, passed, detail))

        def run(runner, docs, mode):
            return {p: dict(error="secret", xml="secret") for p in docs}

        signatures.private_key_rejections(run, check, signatures.NET, signatures.LIBRARY,
                                          {"p256": json.dumps({"password": "secret"})})
        self.assertEqual(len(results), 2)
        self.assertFalse(any(row[1] for row in results))
        self.assertNotIn("secret", str(results))

    def test_composite_private_key_providers(self):
        for supported in (0, 4, 13, 18):
            profiles = sorted(composite.REGISTRY, key=lambda p: p not in composite.CORE)
            capabilities = {p: dict(dotnet=i < supported, portable=True, adapter=True) for i, p in enumerate(profiles)}
            for extended in (False, True):
                providers = signatures.select_providers(capabilities, extended)
                peers = signatures.matrix(extended, True, providers, atomic_only=True)
                pairs = set(signatures.private_key_pairs(peers))
                self.assertEqual(len(pairs), 108 + 4 * supported if extended else 24)
                for profile in composite.profiles(extended):
                    for provider in (signatures.NET, signatures.PORTABLE, signatures.ADAPTER, signatures.TS):
                        expected = provider in peers[profile] and provider in (signatures.NET, signatures.PORTABLE)
                        self.assertEqual((profile, provider, signatures.LIBRARY) in pairs, expected)
                        self.assertEqual((profile, signatures.LIBRARY, provider) in pairs, expected)
                        self.assertEqual((profile, provider, signatures.RUST) in pairs, expected)
                        self.assertEqual((profile, signatures.RUST, provider) in pairs, expected)

    def test_private_key_mismatch_does_not_count_or_disclose_secrets(self):
        profile = signatures.SLH[0]
        peers = {profile: (signatures.NET, signatures.LIBRARY)}
        checks = []

        def check(name, passed, detail):
            checks.append(dict(name=name, passed=passed, detail=detail))

        def run(runner, docs, mode):
            if not docs:
                return {}
            if mode == "--export-key":
                return {profile: dict(pem="-----BEGIN ENCRYPTED PRIVATE KEY-----sensitive",
                                      tag="sensitive", spki="public")}
            if mode == "--import-key":
                return {profile: dict(tag="different", spki="public", xml="signed", error="sensitive")}
            self.fail("A private key mismatch must stop verification")

        signatures.private_key_checks(run, check, "xml", peers)
        self.assertNotIn("sensitive", json.dumps(checks))
        self.assertEqual(sum(c["name"].endswith("/pkcs8") and not c["passed"] for c in checks), 2)
        self.assertEqual(signatures.private_key_coverage(checks, peers)[profile], {"expected": 2, "passed": 0})

    def test_composite_private_key_normalization_requires_matching_rsa_input_and_hybrid_proof(self):
        rsa = "mldsa44-rsa2048-pss-sha256"
        for profile, input_tag, verified, expected in (
            (rsa, "original", True, 1),
            (rsa, "different", True, 0),
            (rsa, "original", False, 0),
            (composite.CORE[0], "original", True, 0),
        ):
            peers = {profile: (signatures.PORTABLE, signatures.LIBRARY)}
            checks = []

            def check(name, passed, detail):
                checks.append(dict(name=name, passed=passed))

            def run(runner, docs, mode):
                if not docs:
                    return {}
                if mode == "--export-key":
                    return {profile: dict(pem="-----BEGIN ENCRYPTED PRIVATE KEY-----", tag="original", spki=proof_pin(profile))}
                if mode == "--import-key":
                    return {profile: dict(tag="reencoded", rsaInputTag=input_tag, spki=proof_pin(profile),
                                          xml="signed", cose=cose_proof(profile).hex())}
                if mode == "--mcbor-verify":
                    self.assertTrue(all(json.loads(doc)["policy"] == signatures.HYBRID for doc in docs.values()))
                    return verify_single_proof(docs)
                self.assertEqual(mode, "--verify")
                self.assertEqual(runner, signatures.LIBRARY)
                self.assertEqual(profile, rsa)
                self.assertEqual(input_tag, "original")
                self.assertEqual(json.loads(docs[profile])["policy"], signatures.HYBRID)
                return {profile: dict(valid=verified, authenticated=True)}

            signatures.private_key_checks(run, check, "xml", peers)
            self.assertEqual(signatures.private_key_coverage(checks, peers)[profile], {"expected": 2, "passed": expected})

    def test_composite_matrix(self):
        self.assertEqual(len(composite.CORE), 4)
        self.assertEqual({name[:7] for name in composite.CORE}, {"mldsa44", "mldsa65", "mldsa87"})
        self.assertEqual(len(composite.REGISTRY), 18)
        self.assertEqual({oid for oid, _ in composite.REGISTRY.values()}, set(range(37, 55)))
        for supported, total in ((4, 494), (13, 593), (18, 648)):
            profiles = sorted(composite.REGISTRY, key=lambda p: p not in composite.CORE)
            capabilities = {p: dict(dotnet=i < supported, portable=True, adapter=True) for i, p in enumerate(profiles)}
            for extended in (False, True):
                providers = signatures.select_providers(capabilities, extended)
                paths = signatures.coverage([], signatures.matrix(extended, True, providers, atomic_only=True))
                self.assertEqual(set(paths), set(composite.profiles(extended)))
                self.assertEqual(sum(row["expected"] for row in paths.values()), total if extended else 64)
                for profile, counts in paths.items():
                    self.assertNotIn("+", profile)
                    expected = (36 if capabilities[profile]["dotnet"] else 25) if extended else 16
                    self.assertEqual(counts, {"passed": 0, "expected": expected})
                    self.assertEqual("adapter" in providers[profile], extended)
                    self.assertEqual("portable" in providers[profile], extended)

    def test_composite_paths_require_distinct_providers(self):
        profile = composite.CORE[0]
        providers = dict.fromkeys(composite.REGISTRY, ["dotnet", "portable", "adapter"])
        peers = ("DCC.NET", "DCC.NET-Portable", "DCC.NET-Adapter", "DCC.TS+Node", "DCC.TS", "DCC.RS")
        checks = [dict(name=f"signatures/{writer}/{profile}/intact/{reader}", passed=True)
                  for writer in peers for reader in peers]
        def counts():
            return signatures.coverage(checks, signatures.matrix(True, True, providers, atomic_only=True))[profile]
        self.assertEqual(counts(), {"passed": 36, "expected": 36})
        checks[1]["passed"] = False
        checks.append(checks[0])
        self.assertEqual(counts(), {"passed": 35, "expected": 36})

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

    def test_dcc_js_namespace_rebinding_preserves_certificate(self):
        for key in ("prefix-aliases", "prefix-default"):
            with self.subTest(key=key):
                original = deepcopy(self.docs[key])
                original.find(".//" + DCC + "content").text = "cert:abc unit:123 dcc:xyz si:123"
                before = ET.tostring(original)
                rebound = ET.fromstring(dcc_js_input(original).encode())
                self.assertEqual(ET.tostring(original), before)
                self.assertEqual(content(rebound), content(original))
                self.assertEqual(projection(rebound), projection(original))
                prefixes = {DCC[1:-1]: "dcc", SI[1:-1]: "si"}
                for node in rebound.iter():
                    self.assertEqual(node.prefix, prefixes[ET.QName(node).namespace])

    def test_dcc_js_rebinding_rejects_signed_and_conflicting_inputs(self):
        signed = deepcopy(self.docs["prefix-default"])
        ET.SubElement(signed, signatures.DS + "Signature")
        with self.assertRaisesRegex(ValueError, "signed XML"):
            dcc_js_input(signed)
        conflicting = ET.XML(b'<cert:root xmlns:cert="https://ptb.de/dcc" xmlns:dcc="urn:other"/>')
        with self.assertRaisesRegex(ValueError, "Conflicting"):
            dcc_js_input(conflicting)

    def test_attachment_base64_lexical_space(self):
        for value in ("", " \r\n\t", "AAEC/f7/", "YQ==", "Y Q\r\n=\t=", "YWI="):
            self.assertTrue(valid_base64(value), repr(value))
        for value in ("A", "A===", "%%%!", "YQ==YQ==", "YQ==!", "Y\u00a0Q==", "AB==", "AAB=", "AAAA="):
            self.assertFalse(valid_base64(value), repr(value))

    def test_attachment_validation_checks_all_elements_and_comment_tails(self):
        xsd = validator()
        for key, doc, expected in shared():
            if key == "attachment" or key.startswith("mut-base64-"):
                self.assertEqual(xsd.validate_tree(doc).is_valid, expected, key)
        doc = deepcopy(self.docs["attachment"])
        data = doc.find(".//" + DCC + "data")
        data.append(deepcopy(data[0]))
        value = data[-1].find(DCC + "dataBase64")
        value.text = "YQ"
        comment = ET.Comment("separator")
        value.append(comment)
        comment.tail = "=="
        self.assertTrue(xsd.validate_tree(doc).is_valid)
        comment.tail = "==!"
        self.assertFalse(xsd.validate_tree(doc).is_valid)

    def test_expanded_domain_projection(self):
        complex_model = projection(self.docs["complex"])
        self.assertEqual(complex_model["admin"]["country"], "DE")
        self.assertEqual(complex_model["admin"]["usedLangs"], ["de", "en"])
        self.assertEqual(complex_model["admin"]["items"][0]["id"], "meter")
        self.assertEqual(complex_model["quantities"][0]["value"], {
            "kind": "complex", "form": "cartesian", "first": "3.00", "second": "-4.00",
            "unit": r"\volt", "unitPhase": None,
        })
        self.assertEqual(projection(self.docs["item-reference"])["quantities"][0]["refId"], ["meter"])
        list_val = projection(self.docs["list"])["quantities"][0]["value"]
        self.assertEqual(list_val["kind"], "list")
        self.assertEqual(list_val["children"][0]["items"][0]["unit"], r"\volt")
        self.assertEqual(projection(self.docs["interval-mu"])["quantities"][0]["value"]["uncertainty"]["kind"],
                         "coverageIntervalMU")
        self.assertEqual(projection(self.docs["attachment"])["attachments"], [{
            "fileName": "Messung.bin", "mimeType": "application/octet-stream", "base64": "AAEC/f7/",
        }])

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

    def test_mcbor_cose_matrix(self):
        ci_providers = {p: ["portable"] for p in composite.CORE}
        ci_peers = mcbor_suite.mcbor_profiles(False, True, ci_providers, dotnet_slh=True)
        self.assertIn("p256", ci_peers)
        self.assertIn("ed25519", ci_peers)
        self.assertIn("hash-ml-dsa-65-with-sha512", ci_peers)
        self.assertIn("hash-slh-dsa-sha2-128f-with-sha256", ci_peers)
        self.assertIn("ed25519+ml-dsa-65", ci_peers)
        self.assertIn("p256+ml-dsa-65", ci_peers)
        self.assertIn("ml-dsa-65+p256", ci_peers)
        self.assertIn("mldsa65-ecdsa-p256-sha512", ci_peers)
        self.assertEqual(ci_peers["ed25519"], (signatures.NET, signatures.LIBRARY, signatures.RUST))
        self.assertEqual(ci_peers["hash-ml-dsa-65-with-sha512"], (signatures.NET, signatures.LIBRARY, signatures.RUST))
        self.assertEqual(ci_peers["mldsa65-ecdsa-p256-sha512"], (signatures.PORTABLE, signatures.LIBRARY, signatures.RUST))
        ci_cov = mcbor_suite.coverage([], ci_peers)
        self.assertEqual(ci_cov["p256"], {"passed": 0, "expected": 9})
        self.assertEqual(ci_cov["p256+ml-dsa-65"], {"passed": 0, "expected": 27})
        # 19 single signatures x 9 and three co-signing profiles x 27.
        self.assertEqual(sum(r["expected"] for r in ci_cov.values()), 252)

        no_pq_peers = mcbor_suite.mcbor_profiles(False, False, ci_providers, dotnet_slh=False)
        self.assertEqual(no_pq_peers["ml-dsa-65"], (signatures.LIBRARY, signatures.RUST))
        self.assertEqual(no_pq_peers["p256+ml-dsa-65"], (signatures.LIBRARY, signatures.RUST))
        self.assertEqual(no_pq_peers["hash-ml-dsa-65-with-sha512"], (signatures.PORTABLE, signatures.LIBRARY, signatures.RUST))
        self.assertEqual(no_pq_peers["slh-dsa-sha2-128f"], (signatures.PORTABLE, signatures.LIBRARY, signatures.RUST))
        self.assertEqual(no_pq_peers["hash-slh-dsa-sha2-128f-with-sha256"], (signatures.PORTABLE, signatures.LIBRARY, signatures.RUST))
        self.assertEqual(no_pq_peers["p256"], (signatures.NET, signatures.LIBRARY, signatures.RUST))

        ext_providers = dict.fromkeys(composite.REGISTRY, ["dotnet", "portable"])
        ext_peers = mcbor_suite.mcbor_profiles(True, True, ext_providers, dotnet_slh=True)
        # All 94 profiles: 5 classical + 6 RSA + 3 ML-DSA + 3 HashML-DSA + 12 SLH-DSA + 12 HashSLH-DSA + 35 duals + 18 composites
        self.assertEqual(len(ext_peers), 5 + 6 + 3 + 3 + 12 + 12 + 35 + 18)
        self.assertEqual(set(ext_peers), set(signatures.all_profiles()))
        self.assertEqual(ext_peers[composite.CORE[0]], (signatures.NET, signatures.PORTABLE, signatures.LIBRARY, signatures.RUST))
        self.assertEqual(ext_peers["hash-ml-dsa-65-with-sha512"], (signatures.NET, signatures.PORTABLE, signatures.LIBRARY, signatures.RUST))
        self.assertEqual(ext_peers["slh-dsa-sha2-128f"], (signatures.NET, signatures.PORTABLE, signatures.LIBRARY, signatures.RUST))
        single = mcbor_suite.mcbor_profiles(False, True, ci_providers, profile_filter="hash-slh-dsa-shake-256f-with-shake256")
        self.assertEqual(list(single), ["hash-slh-dsa-shake-256f-with-shake256"])
        with self.assertRaises(ValueError):
            mcbor_suite.mcbor_profiles(False, True, ci_providers, profile_filter="unknown-cose-profile")

    def test_cose_ts_oracle_and_x5chain_matrix(self):
        self.assertEqual(mcbor_suite.COSE_TS_PROFILES, mcbor_suite.COSE_NET_PROFILES)
        self.assertEqual(len(mcbor_suite.COSE_TS_PROFILES), 16)
        self.assertEqual(len(mcbor_suite.X5CHAIN_CI_SPECS), 10)
        self.assertEqual(len(mcbor_suite.X5CHAIN_EXTENDED_SPECS), 14)

        # Canonical definite-length CBOR byte strings and COSE_Signature unprotected replacement
        self.assertEqual(mcbor_suite._cbor_bstr(b"abc"), b"Cabc")
        self.assertEqual(mcbor_suite._cbor_bstr(bytes(30))[:2], bytes([0x58, 30]))
        self.assertEqual(mcbor_suite._cbor_bstr(bytes(300))[:3], bytes([0x59, 0x01, 0x2C]))
        sample_cose = (
            bytes.fromhex("d8628441a0a0")
            + mcbor_suite._cbor_bstr(bytes.fromhex("1a00013880"))
            + bytes.fromhex("818343a10126a16473706b6942010242dead")
        )
        replaced = mcbor_suite._replace_sig0_unprotected(sample_cose, bytes.fromhex("a11821453003010100"))
        self.assertEqual(mcbor_suite._cbor_skip(replaced, 0), len(replaced))

        # Each integer profile has eight routes. The provisional composite has five.
        for extended, expected_total in ((False, 93), (True, 125)):
            checks = []

            def record_cose(name, passed, detail=""):
                checks.append((name, passed, detail))

            def mock_cose_run(runner, docs, flag):
                if flag in ("--cose-ts-sign", "--cose-net-sign", "--mcbor-sign"):
                    return {k: {"hex": sample_cose.hex(), "keys": ["AQID"] * len(k.split("+"))} for k in docs}
                return {k: {"valid": k.endswith("/intact")} for k in docs}

            counts = mcbor_suite.exercise_cose_ts_interop(mock_cose_run, record_cose, True, extended)
            self.assertTrue(all(p for _, p, _ in checks), checks)
            self.assertEqual(sum(r["expected"] for r in counts.values()), expected_total)
            self.assertEqual(sum(r["passed"] for r in counts.values()), expected_total)
            self.assertEqual(counts["mldsa44-ed25519-sha512"], {"passed": 5, "expected": 5})

        # Two certificate writers, three readers and two key sources per case.
        for extended, expected_total in ((False, 120), (True, 168)):
            x5_checks = []

            def record_x5(name, passed, detail=""):
                x5_checks.append((name, passed, detail))

            def mock_x5_run(runner, docs, flag):
                if flag == "--mcbor-x509-sign":
                    out = {}
                    for spec in docs:
                        mode = spec.split("#")[1]
                        certs = ["MIIB", "MIIC"] if mode.startswith("chain-") else ["MIIB"]
                        chain = list(map(base64.b64decode, certs))
                        headers = {1: -7, 33: chain if len(chain) > 1 else chain[0]}
                        hints = {"spki": b"\x01\x02\x03"} if mode.endswith("-with-spki") else {}
                        slot = [cbor2.dumps(headers), hints, b"signature"]
                        cose = cbor2.CBORTag(98, [b"\xa0", {}, bytes.fromhex("1a00013880"), [slot]])
                        out[spec] = dict(hex=cbor2.dumps(cose).hex(), certs=certs, spki="AQID", subject=f"CN={runner}")
                    return out
                if flag == "--mcbor-sign":
                    return {k: {"hex": sample_cose.hex(), "keys": ["AQID"]} for k in docs}
                if flag == "--mcbor-verify":
                    return {k: {"valid": False, "errors": ["RFC 9881 §8.3 x5chain prohibited"]} for k in docs}
                out = {}
                for k in docs:
                    ok = k.endswith("/trusted-cert") or k.endswith("/embedded-x5chain")
                    subj = "CN=DCC.NET" if "/DCC.NET->" in k else "CN=DCC.TS+Node"
                    out[k] = {"valid": ok, "authenticated": k.endswith("/trusted-cert"),
                              "subjects": [subj] if ok else [], "errors": [] if ok else ["rejected"]}
                return out

            x5_counts = mcbor_suite.exercise_x5chain_interop(mock_x5_run, record_x5, True, extended)
            self.assertTrue(all(p for _, p, _ in x5_checks), x5_checks)
            self.assertEqual(sum(r["expected"] for r in x5_counts.values()), expected_total)
            self.assertEqual(sum(r["passed"] for r in x5_counts.values()), expected_total)
            rfc9881_checks = [n for n, p, _ in x5_checks if "rfc9881-hash-ml-dsa" in n and p]
            self.assertEqual(len(rfc9881_checks), 12)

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
