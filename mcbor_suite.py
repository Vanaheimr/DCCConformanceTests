"""Lossless mCBOR-DCC (v1) wire-identity, XMLDSig-preservation, and COSE_Sign (Tag 98) interoperability."""
import base64
import json
import shutil
from pathlib import Path

from lxml import etree as ET

import composite
import signatures

NET = signatures.NET
PORTABLE = signatures.PORTABLE
LIBRARY = signatures.LIBRARY
ALL = signatures.ALL
PQ = signatures.PQ
HYBRID = signatures.HYBRID

GOOD_PRACTICE_ASSETS = (
    "eichrecht_dc_hpc_charger_v3.4.0.xml",
    "gp_ac_power_impedance_three_phase_v3.4.0.xml",
    "gp_mass_oiml_e1_weights_v3.4.0.xml",
    "gp_pressure_deadweight_balance_v3.4.0.xml",
    "gp_temperature_its90_prt_v3.4.0.xml",
)


def mcbor_profiles(extended, dotnet_pq, providers, profile_filter=None):
    classics = tuple(signatures.CLASSICAL)
    rsa = signatures.RSA if extended else signatures.RSA[:2]
    slh = signatures.SLH if extended else signatures.SLH[:1]
    pq = signatures.POST_QUANTUM
    duals = (*signatures.hybrids(extended), *( () if extended else ("ed25519+ml-dsa-65",) ))
    atomics = composite.profiles(extended)
    universe = (*classics, *rsa, *pq, *slh, *duals, *atomics)
    if profile_filter is not None:
        all_known = (*tuple(signatures.CLASSICAL), *signatures.RSA, *signatures.POST_QUANTUM,
                     *signatures.SLH, *signatures.hybrids(True), *composite.profiles(True))
        if profile_filter not in all_known:
            raise ValueError(f"Unknown mCBOR profile {profile_filter!r}")
        universe = (profile_filter,)

    peers = {}
    for profile in universe:
        if profile in composite.REGISTRY:
            net_peers = []
            for name in providers.get(profile, ()):
                if name == "dotnet":
                    net_peers.append(NET)
                elif name == "portable":
                    net_peers.append(PORTABLE)
            if not net_peers:
                net_peers.append(PORTABLE)
            peers[profile] = (*dict.fromkeys(net_peers), LIBRARY)
        elif any(p.startswith("ml-dsa-") for p in profile.split("+")) and not dotnet_pq:
            peers[profile] = (LIBRARY,)
        else:
            peers[profile] = (NET, LIBRARY)
    return peers


def _flip_payload_reading(raw_bytes):
    # 800.00 in Tag 4 [-2, 80000] encodes 80000 (0x00013880) in big-endian uint32: 1a 00 01 38 80
    needle = bytes.fromhex("1a00013880")
    replacement = bytes.fromhex("1a00013881")
    idx = raw_bytes.find(needle)
    if idx < 0:
        raise ValueError("Expected Tag 44252 800.00 V mantissa bytes in mCBOR payload")
    return raw_bytes[:idx] + replacement + raw_bytes[idx + len(needle):]


def _cose_mutations(profile, hex_str, keys, other):
    raw = bytes.fromhex(hex_str)
    yield "intact", hex_str, keys, ALL, False, True
    yield "post-quantum", hex_str, keys, PQ, False, (
        profile not in signatures.CLASSICAL and profile not in signatures.RSA
    )
    yield "require-hybrid", hex_str, keys, HYBRID, False, ("+" in profile or profile in composite.REGISTRY)
    yield "embedded-intact", hex_str, [], ALL, True, True

    if other is not None and "keys" in other:
        for label, wrong in signatures.wrong_keys(keys, other["keys"]):
            yield label, hex_str, wrong, ALL, False, False
        own_spki = base64.b64decode(keys[0])
        other_spki = base64.b64decode(other["keys"][0])
        if len(own_spki) == len(other_spki) and own_spki in raw:
            swapped = raw.replace(own_spki, other_spki, 1)
            yield "tampered-spki", swapped.hex(), [], ALL, True, False

    yield "tampered-payload", _flip_payload_reading(raw).hex(), keys, ALL, False, False
    # Flip last byte of the final COSE_Signature bstr
    flipped_sig = raw[:-1] + bytes([raw[-1] ^ 0x01])
    yield "changed-signature", flipped_sig.hex(), keys, ALL, False, False

    # Non-deterministic CBOR: trailing byte and indefinite-length outer array (d8 62 84 -> d8 62 9f ... ff)
    yield "trailing-byte", (raw + b"\x00").hex(), keys, ALL, False, False
    if raw.startswith(bytes.fromhex("d86284")):
        indef = bytes.fromhex("d8629f") + raw[3:] + b"\xff"
        yield "indefinite-array", indef.hex(), keys, ALL, False, False


def exercise_documents(run, check, xsd, content, projection, positives):
    inputs = dict(positives)
    originals = {k: ET.fromstring(xml.encode()) for k, xml in positives.items()}
    assets_dir = Path("libs/DCC.NET/DCCTests/TestAssets")
    for asset_name in GOOD_PRACTICE_ASSETS:
        asset_path = assets_dir / asset_name
        if asset_path.exists():
            key = "gp-" + asset_name.removesuffix("_v3.4.0.xml")
            text = asset_path.read_text("utf8")
            doc = ET.fromstring(text.encode())
            if xsd.validate_tree(doc).is_valid:
                inputs[key] = text
                originals[key] = doc

    net_encoded = run(NET, inputs, "--mcbor-dcc-encode")
    ts_encoded = run(LIBRARY, inputs, "--mcbor-dcc-encode")

    net_hex_batch = {}
    ts_hex_batch = {}
    for key in inputs:
        n_res = net_encoded.get(key, {})
        t_res = ts_encoded.get(key, {})
        n_hex = n_res.get("hex", "")
        t_hex = t_res.get("hex", "")
        check(f"mcbor-dcc/encode/DCC.NET/{key}", bool(n_hex) and n_hex.startswith("d9d9f7"), n_res)
        check(f"mcbor-dcc/encode/DCC.TS/{key}", bool(t_hex) and t_hex.startswith("d9d9f7"), t_res)
        if n_hex and t_hex:
            check(f"mcbor-dcc/wire-identical/{key}", n_hex == t_hex,
                  f"len NET={len(n_hex)//2}B vs TS={len(t_hex)//2}B")
        if n_hex:
            net_hex_batch[key] = n_hex
        if t_hex:
            ts_hex_batch[key] = t_hex

    for path_label, reader, batch in (
        ("DCC.NET->DCC.TS", LIBRARY, net_hex_batch),
        ("DCC.TS->DCC.NET", NET, ts_hex_batch),
    ):
        for key, res in run(reader, batch, "--mcbor-dcc-decode").items():
            orig = originals[key]
            check(f"mcbor-dcc/{path_label}/{key}/valid", res.get("valid") is True, res.get("error", res.get("errors")))
            check(f"mcbor-dcc/{path_label}/{key}/model", res.get("model") == projection(orig),
                  res.get("error", res.get("model")))
            if res.get("xml"):
                doc = ET.fromstring(res["xml"].encode())
                verdict = xsd.validate_tree(doc)
                check(f"mcbor-dcc/{path_label}/{key}/xsd", verdict.is_valid, verdict.errors)
                check(f"mcbor-dcc/{path_label}/{key}/content", content(doc) == content(orig), res["xml"][:300])


def exercise_xmldsig_bridge(run, check, dotnet_pq):
    source = Path("vectors/certificate.xml").read_text("utf8")
    bridge_profiles = (
        ("p256", ALL, NET),
        ("mldsa65-ecdsa-p256-sha512", HYBRID, PORTABLE),
        *(
            (("ml-dsa-65", PQ, NET), ("p256+ml-dsa-65", HYBRID, NET), ("ml-dsa-65+p256", HYBRID, NET))
            if dotnet_pq else ()
        ),
    )

    # 1. Non-canonical signed XML guard (pretty-printed input signed raw must be rejected by mCBOR encoder)
    pretty_signed = run(LIBRARY, {"raw:p256#pretty": source}, "--sign")["raw:p256#pretty"]
    if "xml" in pretty_signed:
        for encoder in (NET, LIBRARY):
            guarded = run(encoder, {"non-canonical": pretty_signed["xml"]}, "--mcbor-dcc-encode")["non-canonical"]
            check(f"mcbor-dcc/non-canonical-guard/{encoder}", "error" in guarded and "hex" not in guarded, guarded)

    # 2. Signed Canonical XML -> Cross-language mCBOR + COSE_Sign -> Reconstruct Standard XML -> Verify XMLDSig
    for profile, policy, net_peer in bridge_profiles:
        pair = (net_peer, LIBRARY)
        for xml_writer, cose_signer in (pair, pair[::-1]):
            label = f"mcbor-dcc/xml-bridge/{xml_writer}->cose({cose_signer})/{profile}"
            xml_signed = run(xml_writer, {profile: source}, "--sign")[profile]
            if "xml" not in xml_signed:
                check(label + "/xml-sign", False, xml_signed)
                continue
            cose_signed = run(cose_signer, {"p256": xml_signed["xml"]}, "--mcbor-sign")["p256"]
            if "hex" not in cose_signed:
                check(label + "/cose-sign", False, cose_signed)
                continue

            expected_sig_count = len(profile.split("+"))
            for cose_reader in (NET, LIBRARY):
                req = json.dumps(dict(hex=cose_signed["hex"], profile="p256",
                                      keys=cose_signed["keys"], policy=ALL, embedded=False))
                cose_ver = run(cose_reader, {"v": req}, "--mcbor-verify")["v"]
                check(f"{label}/cose-verify/{cose_reader}",
                      cose_ver.get("valid") is True and cose_ver.get("xmlSigCount") == expected_sig_count, cose_ver)
                reconstructed = cose_ver.get("xml")
                if not reconstructed:
                    continue
                for xml_reader in pair:
                    intact_req = json.dumps(dict(xml=reconstructed, profile=profile,
                                                 keys=xml_signed["keys"], policy=policy, embedded=False))
                    tampered_req = json.dumps(dict(xml=reconstructed.replace(">800.00<", ">800.01<"), profile=profile,
                                                   keys=xml_signed["keys"], policy=policy, embedded=False))
                    ver_res = run(xml_reader, {"intact": intact_req, "tampered": tampered_req}, "--verify")
                    check(f"{label}/reconstructed->{xml_reader}/intact",
                          ver_res["intact"].get("valid") is True, ver_res["intact"])
                    check(f"{label}/reconstructed->{xml_reader}/tampered",
                          ver_res["tampered"].get("valid") is False, ver_res["tampered"])


def exercise_signatures(run, check, export, extended=False, profile_filter=None):
    source = Path("vectors/certificate.xml").read_text("utf8")
    if export:
        shutil.rmtree(Path("results/mcbor"), ignore_errors=True)
    capabilities = run(NET, dict.fromkeys(composite.REGISTRY, ""), "--providers")
    selected = signatures.select_providers(capabilities, extended)
    probe = next(iter(composite.REGISTRY))
    dotnet_pq = bool(capabilities[probe]["adapter"])

    peers = mcbor_profiles(extended, dotnet_pq, selected, profile_filter)
    duals = tuple(p for p in peers if "+" in p)

    all_writers = tuple(dict.fromkeys(w for group in peers.values() for w in group))
    issued = {}
    for writer in all_writers:
        inputs = {p: source for p in peers if writer in peers[p]}
        for pair in duals:
            if writer in peers[pair]:
                inputs[f"first:{pair.split('+')[0]}"] = source
        issued[writer] = run(writer, inputs, "--mcbor-sign")

    requests = {reader: {} for reader in all_writers}
    expected = {}

    def add_case(writer, profile, signed, other):
        name = f"mcbor-signatures/{writer}/{profile}"
        if "hex" not in signed or "keys" not in signed:
            check(name + "/sign", False, signed)
            return
        hex_str = signed["hex"]
        check(name + "/cose-tag98", hex_str.startswith("d86284"), hex_str[:16])
        if export:
            out_dir = Path("results/mcbor")
            out_dir.mkdir(exist_ok=True)
            stem = out_dir / f"{writer}-{profile}"
            Path(str(stem) + ".mcbor").write_bytes(bytes.fromhex(hex_str))
            Path(str(stem) + ".spki.json").write_text(json.dumps(signed["keys"]), encoding="utf8")

        for variant, mut_hex, keys, policy, emb, is_valid in _cose_mutations(profile, hex_str, signed["keys"], other):
            test = f"{name}/{variant}"
            expected[test] = is_valid
            payload = json.dumps(dict(hex=mut_hex, profile=profile, keys=keys, policy=policy, embedded=emb))
            for reader in peers[profile]:
                requests[reader][test] = payload

    for profile, writers in peers.items():
        for writer in writers:
            peer = next((w for w in writers if w != writer), None)
            other = issued[peer][profile] if peer else None
            add_case(writer, profile, issued[writer][profile], other)

    ordered = sorted({(a, b) for pair in duals for a in peers[pair] for b in peers[pair] if a != b})
    for writer, peer in ordered:
        pending = {}
        for pair in duals:
            if writer not in peers[pair] or peer not in peers[pair]:
                continue
            initial = issued[writer][f"first:{pair.split('+')[0]}"]
            if "hex" not in initial:
                check(f"mcbor-signatures/{writer}/first/{pair}", False, initial)
                continue
            pending[f"append:{pair}"] = initial["hex"]
        for name, second in run(peer, pending, "--mcbor-sign").items():
            pair = name.removeprefix("append:")
            initial = issued[writer]["first:" + pair.split("+")[0]]
            if "keys" in second:
                second["keys"] = initial["keys"] + second["keys"]
            add_case(f"{writer}-then-{peer}", pair, second, issued[peer][pair])

    for reader, batch in requests.items():
        for test, res in run(reader, batch, "--mcbor-verify").items():
            check(f"{test}/{reader}", res.get("valid") is expected[test], res)

    passed = {c_name for c_name, ok in ()}  # coverage computed by caller
    return dotnet_pq, peers


def coverage(checks, peers):
    passed = {c["name"] for c in checks if c["passed"]}
    counts = {}
    for profile, group in peers.items():
        writers = group
        if "+" in profile:
            writers += tuple(f"{a}-then-{b}" for a in group for b in group if a != b)
        paths = {f"mcbor-signatures/{writer}/{profile}/intact/{reader}"
                 for writer in writers for reader in group}
        counts[profile] = {"passed": len(paths & passed), "expected": len(paths)}
    return counts
