"""Independent expectations for XMLDSig and COSE document verification."""
import json
import re
from pathlib import Path

import cbor2
from lxml import etree as ET

from suite.crypto.signatures import LIBRARY, NET, RUST
from vectors.schematron import relative, scalar

PEERS = (NET, LIBRARY, RUST)
ALL = "RequireAllPresentValid"


def expected(integrity="valid", trust="trusted", policy="valid", schema="valid", profile="valid",
             domain="valid", *, all_valid=True, accepted=True, indexes=(0,), statuses=None, rules=(), warnings=()):
    statuses = statuses if statuses is not None else (integrity,) * len(indexes)
    return dict(integrity=integrity, keyTrust=trust, authenticated=trust == "trusted", policyStatus=policy,
                schema=schema, schematron=profile, domainValidity=domain, allValid=all_valid, accepted=accepted,
                rules=list(rules), warnings=list(warnings),
                signers=[dict(integrity=status, key=index)
                                            for status, index in zip(statuses, indexes, strict=True)])


def rejected(status, **options):
    return expected(status, "notEstablished", "notChecked", all_valid=False, accepted=False, **options)


def without_embedded_key(fmt, data):
    if fmt == "xml":
        result, count = re.subn(r"<KeyInfo>.*?</KeyInfo>", "", data, flags=re.DOTALL)
        if count != 1:
            raise ValueError("Expected one XML KeyInfo")
        return result
    raw = bytes.fromhex(data)
    prefix = bytes.fromhex("d9d9f7") if data.startswith("d9d9f7") else b""
    body, headers, payload, signatures = cbor2.loads(raw[len(prefix):]).value
    protected, unprotected, signature = signatures[0]
    if "spki" not in unprotected:
        raise ValueError("Expected an embedded COSE public key")
    signer = [protected, {}, signature]
    return (prefix + cbor2.dumps(cbor2.CBORTag(98, [body, headers, payload, [signer]]), canonical=True)).hex()


def scenarios(fmt, signed, bad, warning, dual, unsigned):
    field = "xml" if fmt == "xml" else "hex"
    key = signed["keys"][0]
    other = bad["keys"][0]
    request = dict(format=fmt, data=signed[field], keys=[key], schema=True, schematron=True, policy=ALL, aad="")
    yield "trusted", request, expected()
    yield "second-key", dict(request, keys=[other, key]), expected(indexes=(1,))
    yield "embedded", dict(request, keys=None), expected(trust="untrusted", accepted=False, indexes=(None,))
    bare = without_embedded_key(fmt, signed[field])
    yield "missing-key", dict(request, data=bare, keys=None), rejected("notChecked", indexes=(None,))
    yield "external-only", dict(request, data=bare), expected()
    yield "empty", dict(request, keys=[]), rejected("notChecked", indexes=(None,))
    yield "wrong", dict(request, keys=[other]), rejected("invalid", indexes=(None,))
    yield "unsigned", dict(request, data=unsigned), rejected("unsigned", indexes=())
    yield "malformed", dict(request, data="<" if fmt == "xml" else "ff"), rejected(
        "notChecked", schema="notChecked", profile="notChecked", domain="notChecked", indexes=())
    yield "schema-only", dict(request, schematron=False), expected(
        profile="notChecked", domain="notChecked", accepted=False)
    yield "unchecked", dict(request, schema=False, schematron=False), expected(
        schema="notChecked", profile="notChecked", domain="notChecked", accepted=False)
    for policy in ("RequireHybrid", "RequirePostQuantum"):
        yield policy, dict(request, policy=policy), expected(policy="invalid", all_valid=False, accepted=False)
    yield "warning", dict(request, data=warning[field], keys=warning["keys"]), expected(warnings=("REL-RATIO",))
    semantic = dict(request, data=bad[field], keys=[other], schema=False)
    yield "wrong-uncertainty", semantic, expected(
        profile="invalid", domain="invalid", accepted=False, all_valid=False, rules=("REL-SIGN",))
    yield "two-failures", dict(semantic, policy="RequireHybrid"), expected(
        policy="invalid", profile="invalid", domain="invalid", accepted=False, all_valid=False, rules=("REL-SIGN",))
    yield "wrong-key-and-uncertainty", dict(semantic, keys=[key]), rejected(
        "invalid", profile="invalid", domain="invalid", indexes=(None,), rules=("REL-SIGN",))
    yield from cosignatures(request, dual)
    if fmt == "xml":
        changed = signed[field].replace(">800.00<", ">800.01<")
        yield "changed-value", dict(request, data=changed), rejected("invalid", indexes=(None,))
        invalid = signed[field].replace("measurementResults", "missingResults")
        yield "invalid-xsd", dict(request, data=invalid), rejected(
            "invalid", schema="invalid", profile="notChecked", domain="invalid", indexes=(None,))
    else:
        yield "wrong-aad", dict(request, aad="01"), rejected("invalid", indexes=(None,))
        changed = signed[field][:-2] + f"{int(signed[field][-2:], 16) ^ 1:02x}"
        yield "changed-signature", dict(request, data=changed), rejected("invalid", indexes=(None,))


def cosignatures(request, dual):
    field = "xml" if request["format"] == "xml" else "hex"
    key = request["keys"][0]
    pair = dict(request, data=dual[field], keys=[dual["keys"][0], key])
    yield "cosigned", pair, expected(indexes=(1, 0))
    yield "partial-trust", dict(pair, keys=[key]), rejected(
        "invalid", indexes=(0, None), statuses=("valid", "invalid"))


def exercise(run, check, export):
    source = ET.tostring(scalar("800.00"), encoding="unicode")
    invalid = ET.tostring(relative(scalar(), "-0.1"), encoding="unicode")
    warning = ET.tostring(relative(scalar(uncertainty="expanded"), "0.2", legacy=True), encoding="unicode")
    cases = {}
    for writer in PEERS:
        cosigner = LIBRARY if writer == NET else NET
        encoded = run(writer, {"unsigned": source}, "--mcbor-dcc-encode")["unsigned"]["hex"]
        for fmt, flag, field in (("xml", "--sign", "xml"), ("cose", "--mcbor-sign", "hex")):
            # The Rust batch adapter reuses a key per algorithm. Separate calls
            # guarantee that the wrong-key control uses a different public key.
            issued = run(writer, {"first:p256": source}, flag)
            issued.update(run(writer, {"p256": invalid}, flag))
            signed = issued["first:p256"]
            warned = run(writer, {"p256": warning}, flag)["p256"]
            append = "append:p256+p256"
            dual = run(cosigner, {append: signed[field]}, flag)[append]
            if fmt == "cose" and writer != RUST:
                # Only the negative fixture skips XSD at model construction.
                name = "p256#invalid-xsd"
                broken = source.replace('schemaVersion="3.4.0-rc.4"', 'schemaVersion="invalid"')
                doc = run(writer, {name: broken}, flag)[name]
                cases[f"{writer}/cose/authenticated-invalid-xsd"] = dict(
                    request=dict(format=fmt, data=doc["hex"], keys=doc["keys"], schema=True,
                                 schematron=True, policy=ALL, aad=""),
                    expected=expected(schema="invalid", profile="notChecked", domain="invalid",
                                      all_valid=False, accepted=False))
            for name, request, verdict in scenarios(fmt, signed, issued["p256"], warned, dual,
                                                    source if fmt == "xml" else encoded):
                cases[f"{writer}/{fmt}/{name}"] = dict(request=request, expected=verdict)
            # Keep the existing pair IDs stable and add the remaining directions.
            base = cases[f"{writer}/{fmt}/trusted"]["request"]
            for other in PEERS:
                if other not in (writer, cosigner):
                    pair = run(other, {append: signed[field]}, flag)[append]
                    for name, request, verdict in cosignatures(base, pair):
                        cases[f"{writer}/{fmt}/{other}/{name}"] = dict(request=request, expected=verdict)
    requests = {k: json.dumps(v["request"]) for k, v in cases.items()}
    for reader in PEERS:
        results = run(reader, requests, "--assessment")
        for name, case in cases.items():
            actual = results[name]
            for field, value in case["expected"].items():
                got = actual.get(field)
                check(f"verification/{name}/{reader}/{field}", got == value and type(got) is type(value),
                      f"expected {value}, got {got}" if field in actual else actual)
    if export:
        Path("results/verification.json").write_text(json.dumps(cases, indent=2), encoding="utf8")
    return len(cases)
