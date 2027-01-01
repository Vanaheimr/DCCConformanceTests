"""COSE proofs from imported keys. Only public signature material enters this module."""
import base64
import json

import cbor2

from suite import golden
from suite.crypto import signatures
from suite.crypto.mcbor_suite import flip_payload_reading


# DCC profile section 6.2. The remaining algorithms use their textual profile ID.
ALGORITHMS = {
    "p256": -7, "p384": -35, "p521": -36, "ed25519": -8, "ed448": -8,
    "rsa-sha256": -257, "rsa-sha384": -258, "rsa-sha512": -259,
    "sha256-rsa-MGF1": -37, "sha384-rsa-MGF1": -38, "sha512-rsa-MGF1": -39,
    "ml-dsa-44": -48, "ml-dsa-65": -49, "ml-dsa-87": -50,
}
FIXTURE = golden.ROOT / "voltage"


def check_signer(signer, profile, pin):
    """Check algorithm, public key and signature shape before verification."""
    protected, headers, signature = signer
    if protected != golden.encode({1: ALGORITHMS.get(profile, profile)}):
        raise ValueError("Unexpected protected algorithm")
    if headers != {"spki": base64.b64decode(pin, validate=True)}:
        raise ValueError("Unexpected embedded SPKI")
    if not isinstance(signature, bytes) or not signature:
        raise ValueError("Missing signature")


def component(raw, profile, pin, payload):
    """Check the deterministic envelope and locate the original COSE_Signature bytes."""
    _, attached, [signer] = golden.cose_parts(raw)
    if attached != payload:
        raise ValueError("Unexpected mCBOR-DCC payload")
    check_signer(signer, profile, pin)
    # Tag 98 contains a definite-length array of one signer. Only this array
    # length changes during co-signing. Keep all signed byte strings verbatim.
    offset = len(raw) - len(golden.encode(signer))
    if raw[offset - 1] != 0x81:
        raise ValueError("Expected one signer")
    return raw[:offset - 1], raw[offset:]


def envelope(parts):
    if len(parts) == 1:
        return parts[0][0] + b"\x81" + parts[0][1]
    (prefix, first), (other, second) = parts
    if prefix != other:
        raise ValueError("Different signed COSE bodies")
    return prefix + b"\x82" + first + second


def scenarios(profile, proofs, pins, payload):
    names = profile.split("+")
    parts = [component(proofs[p], p, pins[p], payload) for p in names]
    raw = proofs[profile] if len(parts) == 1 else envelope(parts)
    keys = [pins[p] for p in names]
    policy = signatures.private_key_policy(profile)
    # name, original wire or controlled edit, algorithm order, pins, policy, valid, authenticated
    yield "pinned", raw, profile, keys, policy, True, True
    yield "embedded", raw, profile, [], policy, True, False
    prefix = parts[0][0]
    if not prefix.endswith(payload):
        raise ValueError("Missing attached payload")
    changed = prefix[:-len(payload)] + flip_payload_reading(payload) + raw[len(prefix):]
    yield "changed-payload", changed, profile, keys, policy, False, None
    for i, (body, signer) in enumerate(parts):
        changed = list(parts)
        changed[i] = body, signer[:-1] + bytes([signer[-1] ^ 1])
        yield f"changed-signature-{i}", envelope(changed), profile, keys, policy, False, None
    if len(names) == 2:
        for i, name in enumerate(names):
            # Each signer still proves possession individually but cannot fulfil RequireHybrid alone.
            yield f"single-{i}", proofs[name], name, [pins[name]], signatures.ALL, True, True
            yield f"missing-{1-i}", proofs[name], name, [pins[name]], signatures.HYBRID, False, None


def verify(run, check, writer, reader, profiles, proofs, pins):
    """The original exporter verifies every proof using its own SPKI pins."""
    payload = (FIXTURE / "certificate.cbor").read_bytes()
    canonical = (FIXTURE / "canonical.xml").read_text(encoding="utf8")
    requests = {}
    expectations = {}
    for profile in profiles:
        name = f"private-keys/{profile}/{writer}-to-{reader}/cose"
        try:
            rows = list(scenarios(profile, proofs, pins, payload))
        except (KeyError, ValueError, IndexError, TypeError, cbor2.CBORDecodeError):
            check(name + "/envelope", False, "Missing or inconsistent COSE proof, payload, algorithm or SPKI")
            check(name + "/verified", False, "Invalid COSE proof")
            continue
        check(name + "/envelope", True, "")
        for case, raw, alg, keys, policy, valid, trusted in rows:
            test = name + "/" + case
            requests[test] = json.dumps(dict(hex=raw.hex(), profile=alg, keys=keys, policy=policy,
                                              embedded=case == "embedded", recover=trusted is True))
            expectations[test] = valid, trusted

    for test, result in run(writer, requests, "--mcbor-verify").items():
        valid, trusted = expectations[test]
        ok = result.get("valid") is valid
        check(test + "/valid", ok, "Unexpected COSE validity or signature policy")
        if trusted is not None:
            auth = result.get("authenticated") is trusted
            check(test + "/authenticated", auth, "Unexpected COSE key trust")
        if trusted:
            recovered = result.get("xml") == canonical and result.get("xmlSigCount") == 0
            check(test + "/payload", recovered, "Unexpected recovered certificate")
            if test.endswith("/pinned"):
                check(test.removesuffix("/pinned") + "/verified", ok and auth and recovered,
                      "Exporter rejected COSE signed with the imported key")
