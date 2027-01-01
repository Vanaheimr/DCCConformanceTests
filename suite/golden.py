"""Read-only, language-neutral DCC wire fixtures and cross-writer comparisons."""
import base64
import hashlib
import json
from io import BytesIO
from pathlib import Path

import cbor2
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, ed25519, utils
from lxml import etree as ET

from suite.crypto.signatures import ALL, DS, HYBRID, LIBRARY, NET, PORTABLE, PQ

ROOT = Path("vectors/golden")
SELF_DESCRIBED = bytes.fromhex("d9d9f7")


def encode(value):
    return cbor2.dumps(value, canonical=True)


def cbor_path(raw, offset):
    """Descend into the reference item only, using encoded offsets, even for equal array entries."""
    stream = BytesIO(raw)
    path = "$"
    while stream.tell() <= offset:
        first = stream.read(1)
        if not first:
            break
        major, info = divmod(first[0], 32)
        if major not in (4, 5, 6) or info > 27:
            break
        size = info if info < 24 else int.from_bytes(stream.read(1 << (info - 24)), "big")
        if stream.tell() > offset:
            break
        if major == 6:
            continue
        for i in range(size):
            if major == 5:
                key = cbor2.load(stream)
                field = f".{key}" if isinstance(key, str) else f"[{key}]"
                if stream.tell() > offset:
                    return path + field
            else:
                field = f"[{i}]"
            start = stream.tell()
            cbor2.load(stream)
            if stream.tell() > offset:
                path += field
                stream.seek(start)
                break
        else:
            break
    return path


def difference(expected, actual, *, xml=False):
    if actual == expected:
        return ""
    pos = next((i for i, (x, y) in enumerate(zip(expected, actual)) if x != y), min(len(expected), len(actual)))
    where = f"byte {pos}"
    if xml:
        where += f" (line {expected[:pos].count(b'\n') + 1})"
    elif pos < len(expected):
        try:
            where += " at " + cbor_path(expected, pos)
        except (ValueError, cbor2.CBORDecodeError, EOFError):
            pass

    def window(data):
        if pos == len(data):
            return "EOF"
        part = data[pos:pos + 20]
        return repr(part.decode("utf8", errors="replace")) if xml else part.hex(" ")

    return f"{where}, expected {len(expected)} B {window(expected)}, got {len(actual)} B {window(actual)}"


def compare(check, name, expected, actual, *, xml=False):
    check(name, actual == expected, difference(expected, actual, xml=xml))


def load_manifest(root=ROOT):
    data = json.loads((root / "manifest.json").read_bytes())
    if (data["version"], data["schemaVersion"], data["format"], data["formatVersion"]) != (1, "3.4.0-rc.4", "mCBOR-DCC", 1):
        raise ValueError("Unexpected golden vector profile")
    for group, key in [("documents", "id"), ("cose", "profile")]:
        if not data[group] or len({row[key] for row in data[group]}) != len(data[group]):
            raise ValueError(f"Missing or duplicate {group}")
    paths = {d[key] for d in data["documents"] for key in ("input", "canonical", "mcbor", "signedInfo") if key in d}
    paths.update(c["message"] for c in data["cose"])
    paths.update(s["sigStructure"] for c in data["cose"] for s in c["signatures"])
    inventory = {p.relative_to(root).as_posix() for p in root.rglob("*")
                 if p.is_file() and p not in (root / "manifest.json", root / "README.md")}
    if paths != data["files"].keys() or inventory != paths:
        raise ValueError("Golden file inventory mismatch")
    for name in sorted(paths):
        raw = (root / name).read_bytes()
        if data["files"][name] != dict(bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest()):
            raise ValueError(f"Golden file size or SHA-256 mismatch for {name}")
    return data


def cose_parts(raw):
    """Read one deterministic DCC COSE_Sign with an attached payload."""
    obj = cbor2.loads(raw)
    if not isinstance(obj, cbor2.CBORTag) or obj.tag != 98 or encode(obj) != raw:
        raise ValueError("Expected one deterministic COSE_Sign")
    body, headers, payload, signers = obj.value
    if headers != {} or body != encode({3: "application/vnd.ptb.dcc+cbor"}) or not signers:
        raise ValueError("Unexpected COSE body headers or missing signers")
    if not isinstance(payload, bytes):
        raise ValueError("Expected an attached COSE payload")
    return body, payload, signers


def cose_fields(raw):
    """RFC 9052 section 4.4. Preserve both protected bstr values verbatim."""
    body, payload, signers = cose_parts(raw)
    result = {"body-protected": body, "payload": payload}
    for i, (protected, _, _) in enumerate(signers):
        labels = cbor2.loads(protected)
        if not isinstance(labels, dict) or set(labels) != {1} or encode(labels) != protected:
            raise ValueError(f"Unexpected protected algorithm header at index {i}")
        result[f"{i}/protected"] = protected
        result[f"{i}/Sig_structure"] = encode(["Signature", body, protected, b"", payload])
    return result


def compare_cose(check, name, expected, actual):
    check(name + "/fields", expected.keys() == actual.keys(), list(actual))
    for key in expected:
        if key in actual:
            compare(check, name + "/" + key, expected[key], actual[key])


def check_envelope(row, payload):
    raw = (ROOT / row["message"]).read_bytes()
    fields = cose_fields(raw)
    signers = cbor2.loads(raw).value[3]
    if (fields["payload"] != payload or fields["body-protected"].hex() != row["bodyProtected"]
            or row["externalAAD"] != "" or not row["signatureValid"]):
        raise ValueError("Wrong COSE payload or headers")
    for i, (spec, (protected, headers, signature)) in enumerate(zip(row["signatures"], signers, strict=True)):
        spki = base64.b64decode(spec["spki"], validate=True)
        data = (ROOT / spec["sigStructure"]).read_bytes()
        if (protected != encode({1: spec["algorithm"]}) or protected.hex() != spec["protected"]
                or headers != {"spki": spki} or data != fields[f"{i}/Sig_structure"]):
            raise ValueError(f"Wrong COSE signing inputs at index {i}")
        # Composite verification runs in the DCC libraries, including the portable .NET provider.
        if row["profile"].startswith("mldsa"):
            continue
        key = serialization.load_der_public_key(spki)
        if spec["algorithm"] == -7:
            if len(signature) != 64:
                raise ValueError("Wrong ES256 signature length")
            r, s = (int.from_bytes(part, "big") for part in (signature[:32], signature[32:]))
            key.verify(utils.encode_dss_signature(r, s), data, ec.ECDSA(hashes.SHA256()))
        elif spec["algorithm"] in (-8, -49):
            key.verify(signature, data)
        else:
            raise ValueError("Unexpected signature algorithm")
    return fields


def xml_signature(xml):
    root = ET.fromstring(xml)
    sig, = root.findall(DS + "Signature")
    info = ET.tostring(sig.find(DS + "SignedInfo"), method="c14n", exclusive=True)
    signature = base64.b64decode(sig.findtext(DS + "SignatureValue"), validate=True)
    root.remove(sig)
    digest = hashlib.sha256(ET.tostring(root, method="c14n", exclusive=True)).digest()
    if digest != base64.b64decode(sig.findtext(f"{DS}SignedInfo/{DS}Reference/{DS}DigestValue"), validate=True):
        raise ValueError("Ed25519 XML reference digest mismatch")
    return info, signature


def fixture_pkcs8(label):
    # Public reproducibility seed. No production key material or random input.
    key = ed25519.Ed25519PrivateKey.from_private_bytes(hashlib.sha256(label.encode()).digest())
    return key.private_bytes(serialization.Encoding.DER, serialization.PrivateFormat.PKCS8,
                             serialization.NoEncryption()).hex()

def verification_cases(batch):
    cases = {}
    for profile, req in batch.items():
        raw = bytes.fromhex(req["hex"])
        cases[profile] = json.dumps(req)
        changed = raw[:-1] + bytes([raw[-1] ^ 1])
        cases["changed/" + profile] = json.dumps(req | {"hex": changed.hex()})
    return cases


def exercise(run, check, xsd, export, dotnet_pq):
    manifest = load_manifest()
    inputs, canonical, binary = {}, {}, {}
    for d in manifest["documents"]:
        name = d["id"]
        inputs[name] = (ROOT / d["input"]).read_bytes().decode()
        canonical[name] = (ROOT / d["canonical"]).read_bytes()
        binary[name] = (ROOT / d["mcbor"]).read_bytes()
        for kind, raw in (("input", inputs[name].encode()), ("canonical", canonical[name])):
            verdict = xsd.validate_tree(ET.fromstring(raw))
            check(f"golden/{name}/{kind}/xsd", verdict.is_valid and d["valid"], verdict.errors)
        compare(check, f"golden/{name}/cbor2", binary[name], SELF_DESCRIBED + encode(cbor2.loads(binary[name])))

    documents = {k: dict(input=inputs[k], xml=canonical[k].decode(), hex=binary[k].hex()) for k in inputs}
    for peer in (NET, LIBRARY, "DCC.RS"):
        for mode, option, sources in (
            ("input", "--mcbor-dcc-encode", inputs),
            ("canonical", "--mcbor-dcc-encode", {k: d["xml"] for k, d in documents.items()}),
            ("mcbor", "--mcbor-dcc-decode", {k: d["hex"] for k, d in documents.items()}),
        ):
            for k, result in run(peer, sources, option).items():
                path = f"golden/{peer}/{k}/{mode}"
                check(path + "/read", "xml" in result and "hex" in result and result.get("valid", True), result.get("error"))
                compare(check, path + "/xml", canonical[k], result.get("xml", "").encode(), xml=True)
                compare(check, path + "/mcbor", binary[k], bytes.fromhex(result.get("hex", "")))

    requests = {}
    fixtures = {}
    batches = {NET: {}, PORTABLE: {}, LIBRARY: {}, "DCC.RS": {}}
    for row in manifest["cose"]:
        profile = row["profile"]
        doc = row["document"]
        fixtures[profile] = check_envelope(row, binary[doc])
        policy = HYBRID if "+" in profile or profile.startswith("mldsa") else PQ if profile.startswith("ml-") else ALL
        raw = (ROOT / row["message"]).read_bytes()
        request = dict(profile=profile, keys=[s["spki"] for s in row["signatures"]], policy=policy, hex=raw.hex())
        requests[profile] = dict(request=request, document=doc)
        batches[LIBRARY][profile] = request
        batches["DCC.RS"][profile] = dict(request, recover=True)
        if profile.startswith("mldsa"):
            batches[PORTABLE][profile] = request
        elif dotnet_pq or "ml-dsa-" not in profile:
            batches[NET][profile] = request

    # The independent COSE packages support the integer labels in this corpus.
    numeric = {p: r for p, r in batches[LIBRARY].items() if not p.startswith("mldsa")}
    for peer, runner, mode in (("COSE.NET", NET, "--cose-net-verify"), ("COSE.TS", "COSE.TS", "--cose-ts-verify")):
        for case, result in run(runner, verification_cases(numeric), mode).items():
            check(f"golden/{peer}/{case}", result.get("valid") is (not case.startswith("changed/")), result)

    for peer, batch in batches.items():
        for case, result in run(peer, verification_cases(batch), "--mcbor-verify").items():
            path = f"golden/{peer}/cose/{case}"
            intact = not case.startswith("changed/")
            check(path + "/verify", result.get("valid") is intact, result.get("error", result.get("errors")))
            if intact:
                compare(check, path + "/xml", canonical[requests[case]["document"]], result.get("xml", "").encode(), xml=True)

        # Fresh keys change the unprotected SPKI and signature, not the signed bytes.
        sources = {p: inputs[requests[p]["document"]] for p in batch}
        for profile, result in run(peer, sources, "--mcbor-sign").items():
            path = f"golden/{peer}/cose/{profile}/fresh"
            if "hex" not in result:
                check(path, False, result)
                continue
            compare_cose(check, path, fixtures[profile], cose_fields(bytes.fromhex(result["hex"])))

    ed = next(c for c in manifest["cose"] if c["profile"] == "ed25519")
    key = serialization.load_der_public_key(base64.b64decode(ed["signatures"][0]["spki"]))
    signed = next(d for d in manifest["documents"] if d["id"] == "signed-ed25519")
    expected_info, expected_sig = xml_signature(canonical[signed["id"]])
    xml_requests = {}
    for d in manifest["documents"]:
        if "signatureValid" not in d:
            continue
        name = d["id"]
        info, sig = xml_signature(canonical[name])
        compare(check, f"golden/xml/{name}/SignedInfo", (ROOT / d["signedInfo"]).read_bytes(), info, xml=True)
        try:
            key.verify(sig, info)
            valid = True
        except InvalidSignature:
            valid = False
        check(f"golden/xml/{name}/ed25519", valid is d["signatureValid"], "Unexpected SignedInfo verdict")
        documents[name]["signatureValid"] = d["signatureValid"]
        xml_requests[name] = json.dumps(dict(xml=inputs[name], keys=[ed["signatures"][0]["spki"]],
                                             profile="ed25519", policy=ALL, embedded=False))
    reproduce = dict(xml=inputs[ed["document"]], pkcs8=fixture_pkcs8(ed["testSeedLabel"]))
    for peer in (NET, LIBRARY, "DCC.RS"):
        path = f"golden/{peer}/ed25519"
        result = run(peer, {"test": json.dumps(reproduce)}, "--golden-sign")["test"]
        compare(check, path + "/cose", (ROOT / ed["message"]).read_bytes(), bytes.fromhex(result.get("hex", "")))
        if "xml" in result:
            info, sig = xml_signature(result["xml"].encode())
            compare(check, path + "/SignedInfo", expected_info, info, xml=True)
            compare(check, path + "/SignatureValue", expected_sig, sig)
        else:
            check(path + "/sign", False, result)
        for name, result in run(peer, xml_requests, "--verify").items():
            check(f"{path}/{name}/verify", result.get("valid") is documents[name]["signatureValid"], result)

    if export:
        out = dict(documents=documents, cose=requests, reproduce=reproduce, signed=signed["id"])
        Path("results/golden.json").write_text(json.dumps(out), encoding="utf8")
    return dict(documents=len(documents), cose=len(requests), dotnetCose=len(batches[NET]) + len(batches[PORTABLE]))
