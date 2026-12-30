"""Lossless mCBOR-DCC (v1) wire-identity, XMLDSig-preservation, COSE_Sign (Tag 98), and COSE.NET interoperability."""
import base64
import hashlib
import json
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

import cbor2
from cryptography import x509
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519
from lxml import etree as ET

from suite.crypto import composite
from suite import golden
from suite.crypto import signatures

NET = signatures.NET
PORTABLE = signatures.PORTABLE
LIBRARY = signatures.LIBRARY
RUST = "DCC.RS"
COSE_NET = "COSE.NET"
COSE_TS = "COSE.TS"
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

COSE_NET_PROFILES = (
    "p256", "p384", "p521",
    "ed25519", "ed448",
    "rsa-sha256", "sha256-rsa-MGF1",
    "rsa-sha384", "rsa-sha512", "sha384-rsa-MGF1", "sha512-rsa-MGF1",
    "ml-dsa-44", "ml-dsa-65", "ml-dsa-87",
    "p256+ml-dsa-65",
    "mldsa44-ed25519-sha512",
)
COSE_TS_PROFILES = COSE_NET_PROFILES

X5CHAIN_CI_SPECS = (
    "p256#single-x5chain-only",
    "p256#single-with-spki",
    "p256#chain-x5chain-only",
    "p256#chain-with-spki",
    "p384#chain-x5chain-only",
    "ed25519#single-x5chain-only",
    "ed25519#chain-with-spki",
    "rsa-sha256#single-x5chain-only",
    "rsa-sha256#chain-with-spki",
    "sha256-rsa-MGF1#single-x5chain-only",
)
X5CHAIN_EXTENDED_SPECS = (
    *X5CHAIN_CI_SPECS,
    "p384#single-with-spki",
    "p521#single-x5chain-only",
    "p521#chain-with-spki",
    "sha256-rsa-MGF1#chain-with-spki",
)


def mcbor_profiles(extended, dotnet_pq, providers, dotnet_slh=True, profile_filter=None):
    classics = tuple(signatures.CLASSICAL)
    rsa = signatures.RSA if extended else signatures.RSA[:2]
    pq = signatures.POST_QUANTUM
    hash_ml = tuple(signatures.HASH_ML)
    slh = signatures.SLH if extended else signatures.SLH[:1]
    hash_slh = tuple(signatures.HASH_SLH) if extended else signatures.HASH_CORE
    duals = (*signatures.hybrids(extended), *( () if extended else ("ed25519+ml-dsa-65",) ))
    atomics = composite.profiles(extended)
    universe = (*classics, *rsa, *pq, *hash_ml, *slh, *hash_slh, *duals, *atomics)
    if profile_filter is not None:
        all_known = (
            *tuple(signatures.CLASSICAL), *signatures.RSA, *signatures.POST_QUANTUM,
            *tuple(signatures.HASH_ML), *signatures.SLH, *tuple(signatures.HASH_SLH),
            *signatures.hybrids(True), *composite.profiles(True),
        )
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
        elif profile in signatures.HASH_ML:
            if not dotnet_pq:
                peers[profile] = (PORTABLE, LIBRARY)
            else:
                peers[profile] = (NET, PORTABLE, LIBRARY) if extended else (NET, LIBRARY)
        elif profile in signatures.SLH or profile in signatures.HASH_SLH:
            if not dotnet_slh:
                peers[profile] = (PORTABLE, LIBRARY)
            else:
                peers[profile] = (NET, PORTABLE, LIBRARY) if extended else (NET, LIBRARY)
        elif any(p.startswith("ml-dsa-") for p in profile.split("+")) and not dotnet_pq:
            peers[profile] = (LIBRARY,)
        else:
            peers[profile] = (NET, LIBRARY)
    return {profile: (*group, signatures.RUST) for profile, group in peers.items()}


def _cbor_skip(buf, pos):
    head = buf[pos]
    major = head >> 5
    info = head & 0x1F
    pos += 1
    if info < 24:
        arg = info
    elif info == 24:
        arg, pos = buf[pos], pos + 1
    elif info == 25:
        arg, pos = int.from_bytes(buf[pos:pos + 2], "big"), pos + 2
    elif info == 26:
        arg, pos = int.from_bytes(buf[pos:pos + 4], "big"), pos + 4
    elif info == 27:
        arg, pos = int.from_bytes(buf[pos:pos + 8], "big"), pos + 8
    else:
        raise ValueError(f"Unsupported CBOR additional info {info}")

    if major in (0, 1, 7):
        return pos
    if major in (2, 3):
        return pos + arg
    if major == 4:
        for _ in range(arg):
            pos = _cbor_skip(buf, pos)
        return pos
    if major == 5:
        for _ in range(arg * 2):
            pos = _cbor_skip(buf, pos)
        return pos
    if major == 6:
        return _cbor_skip(buf, pos)
    raise ValueError(f"Unknown CBOR major {major}")


def _flip_payload_reading(raw_bytes):
    # 800.00 in Tag 4 [-2, 80000] encodes 80000 (0x00013880) in big-endian uint32: 1a 00 01 38 80
    needle = bytes.fromhex("1a00013880")
    replacement = bytes.fromhex("1a00013881")
    idx = raw_bytes.find(needle)
    if idx < 0:
        raise ValueError("Expected Tag 44252 800.00 V mantissa bytes in mCBOR payload")
    return raw_bytes[:idx] + replacement + raw_bytes[idx + len(needle):]


def _tamper_payload_decimal_scale(raw_bytes):
    # Change 800.00 ([-2, 80000] = 82 21 1a 00 01 38 80) to 800.000 ([-3, 800000] = 82 22 1a 00 0c 35 00).
    # Same numeric value (800 V), same 7-byte deterministic CBOR length, altered metrological scale.
    needle = bytes.fromhex("82211a00013880")
    replacement = bytes.fromhex("82221a000c3500")
    idx = raw_bytes.find(needle)
    if idx < 0:
        raise ValueError("Expected Tag 4 [-2, 80000] in mCBOR payload")
    return raw_bytes[:idx] + replacement + raw_bytes[idx + len(needle):]


def _strip_second_cose_signature(raw_bytes):
    # d8 62 84 <body_prot> <body_unprot> <payload> 82 <sig0> <sig1> -> ... 81 <sig0>
    if not raw_bytes.startswith(bytes.fromhex("d86284")):
        raise ValueError("Expected Tag 98 4-element COSE_Sign")
    pos = 3
    for _ in range(3):
        pos = _cbor_skip(raw_bytes, pos)
    if raw_bytes[pos] != 0x82:
        raise ValueError("Expected 2-element COSE_Signature array (0x82)")
    sig0_start = pos + 1
    sig0_end = _cbor_skip(raw_bytes, sig0_start)
    return raw_bytes[:pos] + b"\x81" + raw_bytes[sig0_start:sig0_end]


def _downgrade_alg_to_unprotected(raw_bytes):
    # Move alg (1: -7 = 01 26) out of sign_protected into sign_unprotected on a 1-signature COSE_Sign.
    if not raw_bytes.startswith(bytes.fromhex("d86284")):
        return None
    pos = 3
    for _ in range(3):
        pos = _cbor_skip(raw_bytes, pos)
    if raw_bytes[pos] != 0x81:
        return None
    sig_pos = pos + 1
    if raw_bytes[sig_pos] != 0x83:
        return None
    prot_start = sig_pos + 1
    unprot_start = _cbor_skip(raw_bytes, prot_start)
    sig_bstr_start = _cbor_skip(raw_bytes, unprot_start)
    sig_end = _cbor_skip(raw_bytes, sig_bstr_start)
    unprot_head = raw_bytes[unprot_start]
    if (unprot_head >> 5) != 5 or (unprot_head & 0x1F) >= 23:
        return None
    new_unprot = bytes([unprot_head + 1]) + bytes.fromhex("0126") + raw_bytes[unprot_start + 1:sig_bstr_start]
    # Protected header becomes canonical empty map bstr (41 a0) without alg (label 1).
    return raw_bytes[:prot_start] + bytes.fromhex("41a0") + new_unprot + raw_bytes[sig_bstr_start:sig_end]


def _cose_mutations(profile, hex_str, keys, other):
    raw = bytes.fromhex(hex_str)
    yield "intact", profile, hex_str, keys, ALL, False, True
    yield "post-quantum", profile, hex_str, keys, PQ, False, (
        profile not in signatures.CLASSICAL and profile not in signatures.RSA
    )
    yield "require-hybrid", profile, hex_str, keys, HYBRID, False, ("+" in profile or profile in composite.REGISTRY)
    yield "embedded-intact", profile, hex_str, [], ALL, True, True

    if other is not None and "keys" in other:
        for label, wrong in signatures.wrong_keys(keys, other["keys"]):
            yield label, profile, hex_str, wrong, ALL, False, False
        own_spki = base64.b64decode(keys[0])
        other_spki = base64.b64decode(other["keys"][0])
        if len(own_spki) == len(other_spki) and own_spki in raw:
            swapped = raw.replace(own_spki, other_spki, 1)
            yield "tampered-spki", profile, swapped.hex(), [], ALL, True, False

    yield "tampered-payload", profile, _flip_payload_reading(raw).hex(), keys, ALL, False, False
    yield "tampered-scale", profile, _tamper_payload_decimal_scale(raw).hex(), keys, ALL, False, False

    if "+" in profile and len(keys) == 2:
        first_alg = profile.split("+")[0]
        stripped = _strip_second_cose_signature(raw).hex()
        yield "stripped-hybrid-component", first_alg, stripped, [keys[0]], HYBRID, False, False
        yield "stripped-single-still-valid", first_alg, stripped, [keys[0]], ALL, False, True

    downgraded = _downgrade_alg_to_unprotected(raw)
    if downgraded is not None:
        yield "alg-in-unprotected", profile, downgraded.hex(), keys, ALL, False, False

    # Flip last byte of the final COSE_Signature bstr
    flipped_sig = raw[:-1] + bytes([raw[-1] ^ 0x01])
    yield "changed-signature", profile, flipped_sig.hex(), keys, ALL, False, False

    # Non-deterministic CBOR: trailing byte and indefinite-length outer array (d8 62 84 -> d8 62 9f ... ff)
    yield "trailing-byte", profile, (raw + b"\x00").hex(), keys, ALL, False, False
    if raw.startswith(bytes.fromhex("d86284")):
        indef = bytes.fromhex("d8629f") + raw[3:] + b"\xff"
        yield "indefinite-array", profile, indef.hex(), keys, ALL, False, False


def _unsigned_nondeterministic_mutations(canonical_hex):
    raw = bytes.fromhex(canonical_hex)
    # 1. Non-minimal 4-byte uint32 Tag 55799 (da 00 00 d9 f7 instead of 3-byte d9 d9 f7)
    yield "non-minimal-tag", (bytes.fromhex("da0000d9f7") + raw[3:]).hex()
    # 2. Non-minimal integer encoding for formatVersion: 1 (18 01 instead of 01)
    fv_needle = b"mformatVersion\x01"
    if fv_needle in raw:
        yield "non-minimal-int", raw.replace(fv_needle, b"mformatVersion\x18\x01", 1).hex()
    # 3. Unsorted map keys: swap "format": "mCBOR-DCC" (len 6) and "formatVersion": 1 (len 13)
    fmt_entry = b"fformatimCBOR-DCC"
    fv_entry = b"mformatVersion\x01"
    idx_fmt = raw.find(fmt_entry)
    idx_fv = raw.find(fv_entry)
    if idx_fmt >= 0 and idx_fv > idx_fmt:
        middle = raw[idx_fmt + len(fmt_entry):idx_fv]
        unsorted = raw[:idx_fmt] + fv_entry + middle + fmt_entry + raw[idx_fv + len(fv_entry):]
        yield "unsorted-map-keys", unsorted.hex()
    # 4. Duplicate map key: increment outer DccRootMap item count and repeat "format": "mCBOR-DCC"
    map_head = raw[3]
    if (map_head >> 5) == 5 and (map_head & 0x1F) < 23:
        dup = raw[:3] + bytes([map_head + 1]) + fmt_entry + raw[4:]
        yield "duplicate-map-key", dup.hex()
    # 5. Trailing byte after DccRootMap
    yield "trailing-byte", (raw + b"\x00").hex()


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
    rs_encoded = run(RUST, inputs, "--mcbor-dcc-encode")
    rs_hex_batch = {key: row["hex"] for key, row in rs_encoded.items() if row.get("hex")}

    net_hex_batch = {}
    ts_hex_batch = {}
    for key in inputs:
        n_res = net_encoded.get(key, {})
        t_res = ts_encoded.get(key, {})
        n_hex = n_res.get("hex", "")
        t_hex = t_res.get("hex", "")
        r_hex = rs_hex_batch.get(key, "")
        check(f"mcbor-dcc/encode/{RUST}/{key}", r_hex.startswith("d9d9f7"), rs_encoded[key].get("error"))
        golden.compare(check, f"mcbor-dcc/wire-identical/{RUST}/{key}", bytes.fromhex(n_hex), bytes.fromhex(r_hex))
        check(f"mcbor-dcc/encode/DCC.NET/{key}", bool(n_hex) and n_hex.startswith("d9d9f7"), n_res)
        check(f"mcbor-dcc/encode/DCC.TS/{key}", bool(t_hex) and t_hex.startswith("d9d9f7"), t_res)
        if n_hex and t_hex:
            golden.compare(check, f"mcbor-dcc/wire-identical/{key}", bytes.fromhex(n_hex), bytes.fromhex(t_hex))
            golden.compare(check, f"differential/xml/{key}", n_res["xml"].encode(), t_res["xml"].encode(), xml=True)
        if n_hex:
            net_hex_batch[key] = n_hex
        if t_hex:
            ts_hex_batch[key] = t_hex

    for path_label, reader, batch, encoded in (
        ("DCC.NET->DCC.TS", LIBRARY, net_hex_batch, net_encoded),
        ("DCC.TS->DCC.NET", NET, ts_hex_batch, ts_encoded),
        ("DCC.RS->DCC.NET", NET, rs_hex_batch, rs_encoded),
        ("DCC.RS->DCC.TS", LIBRARY, rs_hex_batch, rs_encoded),
        ("DCC.NET->DCC.RS", RUST, net_hex_batch, net_encoded),
        ("DCC.TS->DCC.RS", RUST, ts_hex_batch, ts_encoded),
    ):
        xml_batch = {key: encoded[key]["xml"] for key in batch}
        reparsed = run(reader, xml_batch, "--mcbor-dcc-encode")
        for key, res in run(reader, batch, "--mcbor-dcc-decode").items():
            orig = originals[key]
            for kind, row in (("canonical", reparsed[key]), ("binary", res)):
                path = f"differential/{path_label}/{key}/{kind}"
                golden.compare(check, path + "/xml", xml_batch[key].encode(), row.get("xml", "").encode(), xml=True)
                golden.compare(check, path + "/mcbor", bytes.fromhex(batch[key]), bytes.fromhex(row.get("hex", "")))
            check(f"mcbor-dcc/{path_label}/{key}/valid", res.get("valid") is True, res.get("error", res.get("errors")))
            if reader != RUST:
                check(f"mcbor-dcc/{path_label}/{key}/model", res.get("model") == projection(orig),
                      res.get("error", res.get("model")))
            if res.get("xml"):
                doc = ET.fromstring(res["xml"].encode())
                if reader == RUST:
                    check(f"mcbor-dcc/{path_label}/{key}/projection", projection(doc) == projection(orig), key)
                verdict = xsd.validate_tree(doc)
                check(f"mcbor-dcc/{path_label}/{key}/xsd", verdict.is_valid, verdict.errors)
                check(f"mcbor-dcc/{path_label}/{key}/content", content(doc) == content(orig), res["xml"][:300])

    # Strict deterministic CBOR rejection on unsigned mCBOR-DCC decoders
    sample_hex = net_hex_batch.get("dc-voltage") or next(iter(net_hex_batch.values()), "")
    if sample_hex:
        bad_batch = dict(_unsigned_nondeterministic_mutations(sample_hex))
        for reader in (NET, LIBRARY, RUST):
            for mut_name, res in run(reader, bad_batch, "--mcbor-dcc-decode").items():
                check(f"mcbor-dcc/strict-deterministic/{mut_name}/{reader}",
                      "error" in res and not res.get("valid"), res)
    return len(inputs)


def exercise_xmldsig_bridge(run, check, dotnet_pq, dotnet_slh=True):
    source = Path("vectors/certificate.xml").read_text("utf8")
    bridge_profiles = (
        ("p256", ALL, NET),
        ("ed25519", ALL, NET),
        ("mldsa65-ecdsa-p256-sha512", HYBRID, PORTABLE),
        ("hash-slh-dsa-sha2-128f-with-sha256", PQ, NET if dotnet_slh else PORTABLE),
        *(
            (
                ("ml-dsa-65", PQ, NET),
                ("hash-ml-dsa-65-with-sha512", PQ, NET),
                ("p256+ml-dsa-65", HYBRID, NET),
                ("ml-dsa-65+p256", HYBRID, NET),
            )
            if dotnet_pq else (("hash-ml-dsa-65-with-sha512", PQ, PORTABLE),)
        ),
    )

    # 1. Non-canonical signed XML guard (pretty-printed input signed raw must be rejected by mCBOR encoder)
    pretty_signed = run(LIBRARY, {"raw:p256#pretty": source}, "--sign")["raw:p256#pretty"]
    if "xml" in pretty_signed:
        for encoder in (NET, LIBRARY, RUST):
            guarded = run(encoder, {"non-canonical": pretty_signed["xml"]}, "--mcbor-dcc-encode")["non-canonical"]
            check(f"mcbor-dcc/non-canonical-guard/{encoder}", "error" in guarded and "hex" not in guarded, guarded)

    # 2. Corrupted inner xmlSignatures block must still fail XMLDSig verification even when outer COSE_Sign is valid
    p256_xml = run(NET, {"p256": source}, "--sign")["p256"]
    if "xml" in p256_xml:
        sig_tag = "SignatureValue>"
        pos = p256_xml["xml"].find(sig_tag)
        if pos > 0:
            ch_idx = pos + len(sig_tag) + 4
            flipped_ch = "B" if p256_xml["xml"][ch_idx] == "A" else "A"
            corrupted_xml = p256_xml["xml"][:ch_idx] + flipped_ch + p256_xml["xml"][ch_idx + 1:]
            wrapped = run(LIBRARY, {"p256": corrupted_xml}, "--mcbor-sign")["p256"]
            if "hex" in wrapped:
                cose_ok = run(NET, {"v": json.dumps(dict(
                    hex=wrapped["hex"], profile="p256", keys=wrapped["keys"], policy=ALL, embedded=False
                ))}, "--mcbor-verify")["v"]
                check("mcbor-dcc/xml-bridge/corrupted-inner-xmldsig/cose-outer",
                      cose_ok.get("valid") is True and cose_ok.get("xmlSigCount") == 1, cose_ok)
                if cose_ok.get("xml"):
                    for xml_reader in (NET, LIBRARY, RUST):
                        inner_res = run(xml_reader, {"v": json.dumps(dict(
                            xml=cose_ok["xml"], profile="p256", keys=p256_xml["keys"], policy=ALL, embedded=False
                        ))}, "--verify")["v"]
                        check(f"mcbor-dcc/xml-bridge/corrupted-inner-xmldsig/xml-verify/{xml_reader}",
                              inner_res.get("valid") is False, inner_res)

    # 3. Signed Canonical XML -> Cross-language mCBOR + COSE_Sign -> Reconstruct Standard XML -> Verify XMLDSig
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
            # Compare the exact payload, independently of COSE verification below.
            payload = cbor2.loads(bytes.fromhex(cose_signed["hex"])).value[2]
            # Section 5 requires uppercase UTF-8. Only the XML declaration
            # differs in .NET. Feed the original signed input to every codec.
            declaration = '<?xml version="1.0" encoding="utf-8"?>'
            canonical = xml_signed["xml"]
            if canonical.startswith(declaration):
                canonical = '<?xml version="1.0" encoding="UTF-8"?>' + canonical[len(declaration):]
            encoded = run(RUST, {profile: xml_signed["xml"]}, "--mcbor-dcc-encode")[profile]
            decoded = run(RUST, {profile: payload.hex()}, "--mcbor-dcc-decode")[profile]
            for mode, row in (("encode", encoded), ("decode", decoded)):
                path = f"{label}/{RUST}/{mode}"
                check(path + "/valid", row.get("valid") is True, row.get("error"))
                golden.compare(check, path + "/bytes", payload, bytes.fromhex(row.get("hex", "")))
                golden.compare(check, path + "/xml", canonical.encode(), row.get("xml", "").encode(), xml=True)
            for cose_reader in (NET, LIBRARY, RUST):
                req = json.dumps(dict(hex=cose_signed["hex"], profile="p256",
                                      keys=cose_signed["keys"], policy=ALL, embedded=False, recover=True))
                cose_ver = run(cose_reader, {"v": req}, "--mcbor-verify")["v"]
                check(f"{label}/cose-verify/{cose_reader}",
                      cose_ver.get("valid") is True and cose_ver.get("xmlSigCount") == expected_sig_count, cose_ver)
                reconstructed = cose_ver.get("xml")
                if not reconstructed:
                    continue
                for xml_reader in (*pair, RUST):
                    intact_req = json.dumps(dict(xml=reconstructed, profile=profile,
                                                 keys=xml_signed["keys"], policy=policy, embedded=False))
                    tampered_req = json.dumps(dict(xml=reconstructed.replace(">800.00<", ">800.01<"), profile=profile,
                                                   keys=xml_signed["keys"], policy=policy, embedded=False))
                    ver_res = run(xml_reader, {"intact": intact_req, "tampered": tampered_req}, "--verify")
                    check(f"{label}/reconstructed-by-{cose_reader}->{xml_reader}/intact",
                          ver_res["intact"].get("valid") is True, ver_res["intact"])
                    check(f"{label}/reconstructed-by-{cose_reader}->{xml_reader}/tampered",
                          ver_res["tampered"].get("valid") is False, ver_res["tampered"])


def exercise_cose_net_interop(run, check, dotnet_pq, extended=False):
    """Verify RFC 9052 COSE_Sign wire compatibility against independent COSE.NET (COSESign)."""
    source = Path("vectors/certificate.xml").read_text("utf8")
    active = tuple(
        p for p in COSE_NET_PROFILES
        if extended or p not in ("rsa-sha384", "rsa-sha512", "sha384-rsa-MGF1", "sha512-rsa-MGF1")
    )

    # 1. COSE.NET signs and the DCC libraries verify, including the provisional -58 composite.
    cose_issued = run(NET, {p: source for p in active}, "--cose-net-sign")
    dcc_verify_batches = {NET: {}, PORTABLE: {}, LIBRARY: {}, RUST: {}}
    dcc_expected = {}
    counts = {}

    for profile in active:
        signed = cose_issued[profile]
        if "hex" not in signed:
            check(f"cose-net-interop/COSE.NET/{profile}/sign", False, signed)
            continue
        policy = (
            HYBRID if ("+" in profile or profile in composite.REGISTRY)
            else (PQ if "ml-dsa-" in profile else ALL)
        )
        if profile in composite.REGISTRY:
            readers = (PORTABLE, LIBRARY)
        elif "ml-dsa-" in profile and not dotnet_pq:
            readers = (LIBRARY,)
        else:
            readers = (NET, LIBRARY)

        counts.setdefault(profile, {"passed": 0, "expected": 0})
        raw = bytes.fromhex(signed["hex"])
        tampered_hex = _flip_payload_reading(raw).hex()
        for reader in (*readers, RUST):
            counts[profile]["expected"] += 1
            k_ok = f"cose-net-interop/COSE.NET->{reader}/{profile}/intact"
            k_bad = f"cose-net-interop/COSE.NET->{reader}/{profile}/tampered-payload"
            dcc_expected[k_ok] = True
            dcc_expected[k_bad] = False
            dcc_verify_batches[reader][k_ok] = json.dumps(
                dict(hex=signed["hex"], profile=profile, keys=signed["keys"], policy=policy, embedded=False)
            )
            dcc_verify_batches[reader][k_bad] = json.dumps(
                dict(hex=tampered_hex, profile=profile, keys=signed["keys"], policy=policy, embedded=False)
            )

    for reader, batch in dcc_verify_batches.items():
        for test_name, res in run(reader, batch, "--mcbor-verify").items():
            ok = res.get("valid") is dcc_expected[test_name]
            check(test_name, ok, res)
            if ok and test_name.endswith("/intact"):
                prof = test_name.split("/")[2]
                counts[prof]["passed"] += 1

    # 2. COSE.NET verifies the DCC profiles with integer algorithm labels.
    reverse_profiles = tuple(p for p in active if p not in composite.REGISTRY)
    cose_verify_batch = {}
    cose_expected = {}
    for writer in (NET, LIBRARY, RUST):
        w_inputs = {
            p: source for p in reverse_profiles
            if not (writer == NET and "ml-dsa-" in p and not dotnet_pq)
        }
        for profile, signed in run(writer, w_inputs, "--mcbor-sign").items():
            if "hex" not in signed:
                check(f"cose-net-interop/{writer}->COSE.NET/{profile}/sign", False, signed)
                continue
            counts[profile]["expected"] += 1
            k_ok = f"cose-net-interop/{writer}->COSE.NET/{profile}/intact"
            k_bad = f"cose-net-interop/{writer}->COSE.NET/{profile}/tampered-payload"
            cose_expected[k_ok] = True
            cose_expected[k_bad] = False
            cose_verify_batch[k_ok] = json.dumps(dict(hex=signed["hex"], profile=profile, keys=signed["keys"]))
            cose_verify_batch[k_bad] = json.dumps(
                dict(hex=_flip_payload_reading(bytes.fromhex(signed["hex"])).hex(), profile=profile, keys=signed["keys"])
            )

    for test_name, res in run(NET, cose_verify_batch, "--cose-net-verify").items():
        ok = res.get("valid") is cose_expected[test_name]
        check(test_name, ok, res)
        if ok and test_name.endswith("/intact"):
            prof = test_name.split("/")[2]
            counts[prof]["passed"] += 1

    return counts


def _cbor_bstr(data):
    length = len(data)
    if length < 24:
        return bytes([0x40 | length]) + data
    if length < 0x100:
        return bytes([0x58, length]) + data
    if length < 0x10000:
        return b"\x59" + length.to_bytes(2, "big") + data
    return b"\x5a" + length.to_bytes(4, "big") + data


def _replace_sig0_unprotected(raw_bytes, new_unprot_bytes):
    if not raw_bytes.startswith(bytes.fromhex("d86284")):
        raise ValueError("Expected Tag 98 4-element COSE_Sign")
    pos = 3
    for _ in range(3):
        pos = _cbor_skip(raw_bytes, pos)
    if raw_bytes[pos] != 0x81 or raw_bytes[pos + 1] != 0x83:
        raise ValueError("Expected single 3-element COSE_Signature")
    unprot_start = _cbor_skip(raw_bytes, pos + 2)
    sig_bstr_start = _cbor_skip(raw_bytes, unprot_start)
    return raw_bytes[:unprot_start] + new_unprot_bytes + raw_bytes[sig_bstr_start:]


def exercise_cose_ts_interop(run, check, dotnet_pq, extended=False):
    """Verify RFC 9052 COSE_Sign wire compatibility against independent @vanaheimr/cose (CoseSign)."""
    source = Path("vectors/certificate.xml").read_text("utf8")
    active = tuple(
        p for p in COSE_TS_PROFILES
        if extended or p not in ("rsa-sha384", "rsa-sha512", "sha384-rsa-MGF1", "sha512-rsa-MGF1")
    )

    # 1. @vanaheimr/cose signs -> DCC.TS, DCC.NET (or DCC.NET-Portable for -58), and COSE.NET verify
    cose_issued = run(COSE_TS, {p: source for p in active}, "--cose-ts-sign")
    dcc_verify_batches = {NET: {}, PORTABLE: {}, LIBRARY: {}, RUST: {}}
    cose_net_verify_batch = {}
    expected = {}
    counts = {}

    for profile in active:
        signed = cose_issued[profile]
        if "hex" not in signed:
            check(f"cose-ts-interop/COSE.TS/{profile}/sign", False, signed)
            continue
        policy = (
            HYBRID if ("+" in profile or profile in composite.REGISTRY)
            else (PQ if "ml-dsa-" in profile else ALL)
        )
        if profile in composite.REGISTRY:
            readers = (PORTABLE, LIBRARY)
        elif "ml-dsa-" in profile and not dotnet_pq:
            readers = (LIBRARY,)
        else:
            readers = (NET, LIBRARY)

        counts.setdefault(profile, {"passed": 0, "expected": 0})
        raw = bytes.fromhex(signed["hex"])
        tampered_hex = _flip_payload_reading(raw).hex()
        for reader in (*readers, RUST):
            counts[profile]["expected"] += 1
            k_ok = f"cose-ts-interop/COSE.TS->{reader}/{profile}/intact"
            k_bad = f"cose-ts-interop/COSE.TS->{reader}/{profile}/tampered-payload"
            expected[k_ok] = True
            expected[k_bad] = False
            dcc_verify_batches[reader][k_ok] = json.dumps(
                dict(hex=signed["hex"], profile=profile, keys=signed["keys"], policy=policy, embedded=False)
            )
            dcc_verify_batches[reader][k_bad] = json.dumps(
                dict(hex=tampered_hex, profile=profile, keys=signed["keys"], policy=policy, embedded=False)
            )

        # Also verify @vanaheimr/cose -> COSE.NET (including provisional -58 ML-DSA-44-Ed25519!)
        counts[profile]["expected"] += 1
        cn_ok = f"cose-ts-interop/COSE.TS->COSE.NET/{profile}/intact"
        cn_bad = f"cose-ts-interop/COSE.TS->COSE.NET/{profile}/tampered-payload"
        expected[cn_ok] = True
        expected[cn_bad] = False
        cose_net_verify_batch[cn_ok] = json.dumps(dict(hex=signed["hex"], profile=profile, keys=signed["keys"]))
        cose_net_verify_batch[cn_bad] = json.dumps(dict(hex=tampered_hex, profile=profile, keys=signed["keys"]))

    for reader, batch in dcc_verify_batches.items():
        for test_name, res in run(reader, batch, "--mcbor-verify").items():
            ok = res.get("valid") is expected[test_name]
            check(test_name, ok, res)
            if ok and test_name.endswith("/intact"):
                counts[test_name.split("/")[2]]["passed"] += 1

    for test_name, res in run(NET, cose_net_verify_batch, "--cose-net-verify").items():
        ok = res.get("valid") is expected[test_name]
        check(test_name, ok, res)
        if ok and test_name.endswith("/intact"):
            counts[test_name.split("/")[2]]["passed"] += 1

    # 2. The DCC libraries and COSE.NET sign for @vanaheimr/cose.
    reverse_dcc = tuple(p for p in active if p not in composite.REGISTRY)
    cose_ts_verify_batch = {}
    for writer, sign_flag, prof_list in (
        (NET, "--mcbor-sign", tuple(p for p in reverse_dcc if not ("ml-dsa-" in p and not dotnet_pq))),
        (LIBRARY, "--mcbor-sign", reverse_dcc),
        (RUST, "--mcbor-sign", reverse_dcc),
        (NET, "--cose-net-sign", active),
    ):
        writer_label = COSE_NET if sign_flag == "--cose-net-sign" else writer
        for profile, signed in run(writer, {p: source for p in prof_list}, sign_flag).items():
            if "hex" not in signed:
                check(f"cose-ts-interop/{writer_label}->COSE.TS/{profile}/sign", False, signed)
                continue
            counts[profile]["expected"] += 1
            k_ok = f"cose-ts-interop/{writer_label}->COSE.TS/{profile}/intact"
            k_bad = f"cose-ts-interop/{writer_label}->COSE.TS/{profile}/tampered-payload"
            expected[k_ok] = True
            expected[k_bad] = False
            cose_ts_verify_batch[k_ok] = json.dumps(dict(hex=signed["hex"], profile=profile, keys=signed["keys"]))
            cose_ts_verify_batch[k_bad] = json.dumps(
                dict(hex=_flip_payload_reading(bytes.fromhex(signed["hex"])).hex(), profile=profile, keys=signed["keys"])
            )

    for test_name, res in run(COSE_TS, cose_ts_verify_batch, "--cose-ts-verify").items():
        ok = res.get("valid") is expected[test_name]
        check(test_name, ok, res)
        if ok and test_name.endswith("/intact"):
            counts[test_name.split("/")[2]]["passed"] += 1

    return counts


def _certificate_headers(signed, mode):
    """Compare the actual protected bytes with the independently supplied DER chain."""
    envelope = cbor2.loads(bytes.fromhex(signed["hex"]))
    body, extra, payload, slots = envelope.value
    (protected, hints, signature), = slots
    headers = cbor2.loads(protected)
    chain = [base64.b64decode(cert) for cert in signed["certs"]]
    spki = {"spki": base64.b64decode(signed["spki"])} if mode.endswith("-with-spki") else {}
    expected = chain if mode.startswith("chain-") else chain[0]
    ok = (envelope.tag == 98 and len(chain) == (2 if mode.startswith("chain-") else 1)
          and headers.get(33) == expected and 34 not in headers and dict(hints) == spki
          and not {33, 34}.intersection(cbor2.loads(body)) and not {33, 34}.intersection(extra))
    # Keep the leaf and its public key. Removing the issuer must still break the signature.
    headers[33] = chain[0] if len(chain) > 1 else [chain[0], chain[0]]
    changed = [golden.encode(headers), dict(hints), signature]
    mutated = golden.encode(cbor2.CBORTag(98, [body, dict(extra), payload, [changed]]))
    return ok, mutated.hex()


def exercise_x5chain_interop(run, check, dotnet_pq, extended=False):
    """Verify RFC 9360 COSE x5chain (protected signer label 33) interoperability."""
    source = Path("vectors/certificate.xml").read_text("utf8")
    specs = X5CHAIN_EXTENDED_SPECS if extended else X5CHAIN_CI_SPECS
    writers = (NET, LIBRARY)
    issued = {w: run(w, {s: source for s in specs}, "--mcbor-x509-sign") for w in writers}

    verify_batches = {NET: {}, LIBRARY: {}, signatures.RUST: {}}
    expected = {}
    expected_subject = {}
    counts = {s: {"passed": 0, "expected": 0} for s in specs}

    for spec in specs:
        alg, mode = spec.split("#", 1)
        include_spki = mode.endswith("-with-spki")
        for writer in writers:
            peer = LIBRARY if writer == NET else NET
            signed = issued[writer][spec]
            other = issued[peer][spec]
            if "hex" not in signed or "certs" not in signed or "hex" not in other:
                check(f"mcbor-x5chain/{writer}/{spec}/sign", False, signed)
                continue

            raw = bytes.fromhex(signed["hex"])
            leaf_cert = signed["certs"][0]
            other_cert = other["certs"][0]
            other_cert_der = base64.b64decode(other_cert)
            own_spki_der = base64.b64decode(signed["spki"])
            headers_ok, changed_chain = _certificate_headers(signed, mode)
            check(f"mcbor-x5chain/{writer}/{spec}/protected-chain", headers_ok, spec)

            for reader in verify_batches:
                counts[spec]["expected"] += 2
                base_name = f"mcbor-x5chain/{writer}->{reader}/{spec}"

                # Positive: trusted X.509 certificate verification + embedded x5chain verification
                t_ok = f"{base_name}/trusted-cert"
                e_ok = f"{base_name}/embedded-x5chain"
                expected[t_ok] = True
                expected[e_ok] = True
                if reader == NET:
                    expected_subject[e_ok] = signed["subject"]
                verify_batches[reader][t_ok] = json.dumps(
                    dict(hex=signed["hex"], profile=alg, certs=[leaf_cert], policy=ALL, embedded=False)
                )
                verify_batches[reader][e_ok] = json.dumps(
                    dict(hex=signed["hex"], profile=alg, certs=[], policy=ALL, embedded=True)
                )

                # Negative 1: Wrong trusted X.509 certificate
                k_wrong = f"{base_name}/wrong-x509-cert"
                expected[k_wrong] = False
                verify_batches[reader][k_wrong] = json.dumps(
                    dict(hex=signed["hex"], profile=alg, certs=[other_cert], policy=ALL, embedded=False)
                )

                # Negative 2: Tampered Tag 44252 payload reading
                k_tampered = f"{base_name}/tampered-payload"
                expected[k_tampered] = False
                verify_batches[reader][k_tampered] = json.dumps(
                    dict(hex=_flip_payload_reading(raw).hex(), profile=alg, certs=[leaf_cert], policy=ALL, embedded=False)
                )

                changes = {
                    "changed-issuer": changed_chain,
                    "duplicate-chain": _replace_sig0_unprotected(
                        raw, golden.encode({33: base64.b64decode(leaf_cert)})).hex(),
                    "mismatched-spki": _replace_sig0_unprotected(
                        raw, golden.encode({"spki": base64.b64decode(other["spki"])})).hex(),
                }
                for suffix, changed in changes.items():
                    name = f"{base_name}/{suffix}"
                    expected[name] = False
                    verify_batches[reader][name] = json.dumps(
                        dict(hex=changed, profile=alg, certs=[leaf_cert], policy=ALL, embedded=False))

                # Conflicting unprotected chain alongside the protected signer certificate.
                if include_spki:
                    # RFC 8949 canonical map key order: int 33 (0x18 0x21) precedes text "spki" (0x64 ...)
                    mismatched_unprot = (
                        b"\xa2\x18\x21" + _cbor_bstr(other_cert_der) + b"dspki" + _cbor_bstr(own_spki_der)
                    )
                    mismatched_hex = _replace_sig0_unprotected(raw, mismatched_unprot).hex()
                    for suffix, emb, certs_arg in (
                        ("mismatched-x5chain-spki-embedded", True, []),
                        ("mismatched-x5chain-spki-trusted", False, [leaf_cert]),
                    ):
                        k_mis = f"{base_name}/{suffix}"
                        expected[k_mis] = False
                        verify_batches[reader][k_mis] = json.dumps(
                            dict(hex=mismatched_hex, profile=alg, certs=certs_arg, policy=ALL, embedded=emb)
                        )
                else:
                    swapped_unprot = b"\xa1\x18\x21" + _cbor_bstr(other_cert_der)
                    swapped_hex = _replace_sig0_unprotected(raw, swapped_unprot).hex()
                    for suffix, emb, certs_arg in (
                        ("swapped-x5chain-only-embedded", True, []),
                        ("swapped-x5chain-only-trusted", False, [leaf_cert]),
                    ):
                        k_swap = f"{base_name}/{suffix}"
                        expected[k_swap] = False
                        verify_batches[reader][k_swap] = json.dumps(
                            dict(hex=swapped_hex, profile=alg, certs=certs_arg, policy=ALL, embedded=emb)
                        )

                # Negative 4: Malformed DER inside 33: x5chain and empty 33: [] array (tested on canonical p256)
                if spec == "p256#single-x5chain-only":
                    malformed_hex = _replace_sig0_unprotected(raw, bytes.fromhex("a11821453003010100")).hex()
                    empty_arr_hex = _replace_sig0_unprotected(raw, bytes.fromhex("a1182180")).hex()
                    for suffix, bad_hex in (("malformed-x5chain-der", malformed_hex), ("empty-x5chain-array", empty_arr_hex)):
                        k_bad = f"{base_name}/{suffix}"
                        expected[k_bad] = False
                        verify_batches[reader][k_bad] = json.dumps(
                            dict(hex=bad_hex, profile=alg, certs=[], policy=ALL, embedded=True)
                        )

    for reader, batch in verify_batches.items():
        for test_name, res in run(reader, batch, "--mcbor-x509-verify").items():
            subj = expected_subject.get(test_name)
            subj_ok = True if subj is None else any(subj in s for s in res.get("subjects", ()))
            ok = (res.get("valid") is expected[test_name] and subj_ok and
                  res.get("authenticated") is test_name.endswith("/trusted-cert"))
            check(test_name, ok, res)
            if ok and (test_name.endswith("/trusted-cert") or test_name.endswith("/embedded-x5chain")):
                counts[test_name.split("/")[2]]["passed"] += 1

    # Negative 5: RFC 9881 §8.3 prohibition — x5chain (33) MUST be rejected on HashML-DSA COSE_Signature
    sample_cert_b64 = issued[NET].get("p256#single-x5chain-only", {}).get("certs", [None])[0]
    hash_ml_prof = "hash-ml-dsa-65-with-sha512"
    net_hash_peer = NET if dotnet_pq else PORTABLE
    if sample_cert_b64:
        sample_cert_der = base64.b64decode(sample_cert_b64)
        for h_writer in (net_hash_peer, LIBRARY):
            h_signed = run(h_writer, {hash_ml_prof: source}, "--mcbor-sign")[hash_ml_prof]
            if "hex" not in h_signed:
                check(f"mcbor-x5chain/rfc9881-hash-ml-dsa/{h_writer}/sign", False, h_signed)
                continue
            h_raw = bytes.fromhex(h_signed["hex"])
            h_spki = base64.b64decode(h_signed["keys"][0])
            injected_unprot = b"\xa2\x18\x21" + _cbor_bstr(sample_cert_der) + b"dspki" + _cbor_bstr(h_spki)
            injected_hex = _replace_sig0_unprotected(h_raw, injected_unprot).hex()
            for h_reader in (net_hash_peer, LIBRARY, signatures.RUST):
                reqs = {
                    "trusted": json.dumps(dict(
                        hex=injected_hex, profile=hash_ml_prof, keys=h_signed["keys"], policy=PQ, embedded=False
                    )),
                    "embedded": json.dumps(dict(
                        hex=injected_hex, profile=hash_ml_prof, keys=[], policy=PQ, embedded=True
                    )),
                }
                for mode_key, res in run(h_reader, reqs, "--mcbor-verify").items():
                    err_text = " ".join(res.get("errors", ())).lower()
                    check(
                        f"mcbor-x5chain/rfc9881-hash-ml-dsa/{h_writer}->{h_reader}/{mode_key}",
                        res.get("valid") is False and ("x5chain" in err_text or "9881" in err_text),
                        res,
                    )

    return counts


X5T_SPECS = (
    "p256#chain-x5chain-only#x5t",
    "p384#single-with-spki#x5t",
    "ed25519#chain-with-spki#x5t",
    "rsa-sha256#single-x5chain-only#x5t",
)


def rust_certificate_bindings(run, check, source):
    """Issue a fresh test certificate for the public Ed25519 reproducibility key."""
    fixture = next(c for c in golden.load_manifest()["cose"] if c["profile"] == "ed25519")
    spki = base64.b64decode(fixture["signatures"][0]["spki"], validate=True)
    issuer = ed25519.Ed25519PrivateKey.generate()
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder()
            .subject_name(x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "DCC.RS test leaf")]))
            .issuer_name(x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "Run-local test issuer")]))
            .serial_number(x509.random_serial_number()).public_key(serialization.load_der_public_key(spki))
            .not_valid_before(now - timedelta(minutes=5)).not_valid_after(now + timedelta(hours=1))
            .sign(issuer, None))
    der = cert.public_bytes(serialization.Encoding.DER)
    leaf = base64.b64encode(der).decode("ascii")
    request = dict(xml=source, pkcs8=golden.fixture_pkcs8(fixture["testSeedLabel"]), leaf=leaf)
    issued = run(RUST, {"test": json.dumps(request)}, "--golden-sign")["test"]
    cases = {}
    for mode in ("x5chain", "x5t"):
        if mode not in issued:
            check(f"mcbor-{mode}/{RUST}/sign", False, issued)
            continue
        raw = bytes.fromhex(issued[mode])
        protected, extra, _ = cbor2.loads(raw).value[3][0]
        binding = {33: der} if mode == "x5chain" else {34: [-16, hashlib.sha256(der).digest()]}
        hints = {"spki": spki} if mode == "x5chain" else {"spki": spki, 33: der}
        check(f"mcbor-{mode}/{RUST}/headers", cbor2.loads(protected) == {1: -8, **binding}
              and dict(extra) == hints, mode)
        for variant, wire in (("original", raw), ("changed", raw.replace(der, der[:-1] + bytes([der[-1] ^ 1])))):
            for embedded in (True, False):
                name = f"{mode}/{variant}/" + ("embedded" if embedded else "trusted")
                cases[name] = json.dumps(dict(hex=wire.hex(), profile="ed25519", policy=ALL,
                                              embedded=embedded, certs=[] if embedded else [leaf]))
    for reader in (NET, LIBRARY, RUST):
        for name, result in run(reader, cases, "--mcbor-x509-verify").items():
            valid = "/original/" in name
            check(f"mcbor-cert/{RUST}->{reader}/{name}", result.get("valid") is valid and
                  result.get("authenticated") is (valid and name.endswith("/trusted")), result)


def exercise_x5t_interop(run, check):
    """Both libraries also sign a leaf thumbprint with the chain outside the protected map."""
    source = Path("vectors/certificate.xml").read_text("utf8")
    rust_certificate_bindings(run, check, source)
    writers = (NET, LIBRARY)
    issued = {w: run(w, {s: source for s in X5T_SPECS}, "--mcbor-x509-sign") for w in writers}
    batches = {reader: {} for reader in (*writers, signatures.RUST)}
    expected = {}
    for writer in writers:
        for spec in X5T_SPECS:
            alg, mode, _ = spec.split("#")
            signed = issued[writer][spec]
            if "hex" not in signed or "certs" not in signed:
                check(f"mcbor-x5t/{writer}/{spec}/sign", False, signed)
                continue
            raw = bytes.fromhex(signed["hex"])
            protected, extra, _ = cbor2.loads(raw).value[3][0]
            headers = cbor2.loads(protected)
            chain = [base64.b64decode(cert) for cert in signed["certs"]]
            leaf = chain[0]
            hints = {33: tuple(chain) if mode.startswith("chain-") else leaf}
            if mode.endswith("-with-spki"):
                hints["spki"] = base64.b64decode(signed["spki"])
            check(f"mcbor-x5t/{writer}/{spec}/protected-thumbprint",
                  len(chain) == (2 if mode.startswith("chain-") else 1)
                  and headers.get(34) == [-16, hashlib.sha256(leaf).digest()] and 33 not in headers
                  and dict(extra) == hints, spec)
            # The altered leaf keeps its public key, so only the signed thumbprint can expose it.
            altered = leaf[:-1] + bytes([leaf[-1] ^ 1])
            other = base64.b64decode(issued[LIBRARY if writer == NET else NET][spec]["certs"][0])
            variants = {"original": (raw, True),
                        "leaf-only": (_replace_sig0_unprotected(raw, golden.encode({33: leaf})), True),
                        "missing": (_replace_sig0_unprotected(raw, golden.encode({})), False),
                        "altered-leaf": (_replace_sig0_unprotected(raw, golden.encode({33: altered})), False),
                        "swapped": (_replace_sig0_unprotected(raw, golden.encode({33: other})), False)}
            for reader in batches:
                for name, (wire, valid) in variants.items():
                    for key in ("embedded", "trusted"):
                        test_name = f"mcbor-x5t/{writer}->{reader}/{spec}/{name}/{key}"
                        expected[test_name] = (valid, signed["subject"] if reader == NET else None)
                        batches[reader][test_name] = json.dumps(dict(
                            hex=wire.hex(), profile=alg, policy=ALL, embedded=key == "embedded",
                            certs=signed["certs"][:1] if key == "trusted" else []))
    for reader, batch in batches.items():
        for test_name, result in run(reader, batch, "--mcbor-x509-verify").items():
            valid, subject = expected[test_name]
            subject_ok = subject is None or list(result.get("subjects", ())) == ([subject] if valid else [])
            check(test_name, result.get("valid") is valid and subject_ok and
                  result.get("authenticated") is (valid and test_name.endswith("/trusted")), result)


def exercise_signatures(run, check, export, extended=False, profile_filter=None):
    source = Path("vectors/certificate.xml").read_text("utf8")
    if export:
        shutil.rmtree(Path("results/mcbor"), ignore_errors=True)
    capabilities = run(NET, dict.fromkeys(composite.REGISTRY, ""), "--providers")
    selected = signatures.select_providers(capabilities, extended)
    probe = next(iter(composite.REGISTRY))
    dotnet_pq = bool(capabilities[probe]["adapter"])
    dotnet_slh = bool(capabilities[probe]["slh"])

    peers = mcbor_profiles(extended, dotnet_pq, selected, dotnet_slh, profile_filter)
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
    first_fields = {}

    def add_case(writer, profile, signed, other):
        name = f"mcbor-signatures/{writer}/{profile}"
        if "hex" not in signed or "keys" not in signed:
            check(name + "/sign", False, signed)
            return
        hex_str = signed["hex"]
        check(name + "/cose-tag98", hex_str.startswith("d86284"), hex_str[:16])
        # Ignore only signer-specific material. Compare direct and appended signatures in order.
        fields = golden.cose_fields(bytes.fromhex(hex_str))
        if profile in first_fields:
            peer, reference = first_fields[profile]
            golden.compare_cose(check, f"differential/cose/{profile}/{peer}->{writer}", reference, fields)
        else:
            first_fields[profile] = writer, fields
        if export:
            out_dir = Path("results/mcbor")
            out_dir.mkdir(exist_ok=True)
            stem = out_dir / f"{writer}-{profile}"
            Path(str(stem) + ".mcbor").write_bytes(bytes.fromhex(hex_str))
            Path(str(stem) + ".spki.json").write_text(json.dumps(signed["keys"]), encoding="utf8")

        for variant, mut_prof, mut_hex, keys, policy, emb, is_valid in _cose_mutations(profile, hex_str, signed["keys"], other):
            test = f"{name}/{variant}"
            expected[test] = is_valid
            payload = json.dumps(dict(hex=mut_hex, profile=mut_prof, keys=keys, policy=policy, embedded=emb))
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
            signatures.check_rust_trust(check, test, reader, res, expected[test])

    return dotnet_pq, dotnet_slh, peers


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
