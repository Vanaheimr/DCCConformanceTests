"""Exchange signed XML and, in dedicated pipe-only tests, encrypted ephemeral keys."""
import base64
import json
import secrets
import shutil
from pathlib import Path

from lxml import etree as ET
from suite.crypto import composite

DS = "{http://www.w3.org/2000/09/xmldsig#}"
DS11 = "{http://www.w3.org/2009/xmldsig11#}"
DCC = "{https://ptb.de/dcc}"
NET, TS = "DCC.NET", "DCC.TS+Node"
LIBRARY = "DCC.TS"
RUST = "DCC.RS"
SIGNERS = (NET, TS, LIBRARY, RUST)
PORTABLE = "DCC.NET-Portable"
ADAPTER = "DCC.NET-Adapter"
PROVIDERS = {"dotnet": NET, "portable": PORTABLE, "adapter": ADAPTER}
EDDSA = ("ed25519", "ed448")
CLASSICAL = {"p256": 64, "p384": 96, "p521": 132, "ed25519": 64, "ed448": 114}
POST_QUANTUM = ("ml-dsa-44", "ml-dsa-65", "ml-dsa-87")
REVERSE_HYBRIDS = ("ml-dsa-65+p256", "ml-dsa-87+ed448")
RSA = ("rsa-sha256", "sha256-rsa-MGF1", "rsa-sha384", "rsa-sha512", "sha384-rsa-MGF1", "sha512-rsa-MGF1")
SLH = tuple(f"slh-dsa-{h}-{bits}{mode}" for h in ("sha2", "shake")
            for bits in (128, 192, 256) for mode in ("f", "s"))
# NIST CSOR HashML-DSA signature and key identifiers (SHA-512).
HASH_ML = {
    "hash-ml-dsa-44-with-sha512": 32,
    "hash-ml-dsa-65-with-sha512": 33,
    "hash-ml-dsa-87-with-sha512": 34,
}
ML_KEY_SIZES = {32: 1312, 33: 1952, 34: 2592}
ML_SIGNATURE_SIZES = {32: 2420, 33: 3309, 34: 4627}
# RFC 9909 algorithm identifiers, in the NIST signature algorithm arc.
HASH_SLH = {
    "hash-slh-dsa-sha2-128s-with-sha256": 35,
    "hash-slh-dsa-sha2-128f-with-sha256": 36,
    "hash-slh-dsa-sha2-192s-with-sha512": 37,
    "hash-slh-dsa-sha2-192f-with-sha512": 38,
    "hash-slh-dsa-sha2-256s-with-sha512": 39,
    "hash-slh-dsa-sha2-256f-with-sha512": 40,
    "hash-slh-dsa-shake-128s-with-shake128": 41,
    "hash-slh-dsa-shake-128f-with-shake128": 42,
    "hash-slh-dsa-shake-192s-with-shake256": 43,
    "hash-slh-dsa-shake-192f-with-shake256": 44,
    "hash-slh-dsa-shake-256s-with-shake256": 45,
    "hash-slh-dsa-shake-256f-with-shake256": 46,
}
PREHASH = HASH_ML | HASH_SLH
HASH_CORE = ("hash-slh-dsa-sha2-128f-with-sha256",)
ALL = "RequireAllPresentValid"
PQ = "RequirePostQuantum"
HYBRID = "RequireHybrid"


def hybrids(extended):
    if not extended:
        return ("p256+ml-dsa-65", "ml-dsa-65+p256")
    return tuple(f"{classic}+{pq}" for classic in (*CLASSICAL, *RSA) for pq in POST_QUANTUM) + REVERSE_HYBRIDS


def select_providers(capabilities, extended):
    selected = {}
    for profile, support in capabilities.items():
        names = [name for name in PROVIDERS if support[name]]
        selected[profile] = names if extended else names[:1]
    return selected


def standalone(extended):
    return (*CLASSICAL, *POST_QUANTUM, *HASH_ML, *(RSA if extended else RSA[:2]),
            *(SLH if extended else SLH[:1]), *(HASH_SLH if extended else HASH_CORE))


def participants(profile, dotnet_pq, providers, dotnet_slh=True, extended=False):
    if profile in composite.REGISTRY:
        return (TS, LIBRARY, RUST, *(PROVIDERS[name] for name in providers[profile]))
    if profile in RSA:
        return SIGNERS
    if profile in PREHASH:
        # The independent node:crypto adapter implements only the pure modes.
        supported = dotnet_pq if profile in HASH_ML else dotnet_slh
        if not supported:
            return (PORTABLE, LIBRARY, RUST)
        return (NET, LIBRARY, RUST, PORTABLE) if extended else (NET, LIBRARY, RUST)
    if profile in SLH:
        if not dotnet_slh:
            return (PORTABLE, TS, LIBRARY, RUST)
        return (*SIGNERS, PORTABLE) if extended else SIGNERS
    return SIGNERS if dotnet_pq or profile in CLASSICAL else (TS, LIBRARY, RUST)


def all_profiles(atomic_only=False):
    standard = () if atomic_only else (*standalone(True), *hybrids(True))
    return (*standard, *composite.profiles(True))


def matrix(extended, dotnet_pq, providers, atomic_only=False, dotnet_slh=True, profile_filter=None):
    if profile_filter is not None:
        if profile_filter not in all_profiles(atomic_only):
            raise ValueError(f"Unknown profile {profile_filter!r}")
        selected = (profile_filter,)
    else:
        standard = () if atomic_only else (*standalone(extended), *hybrids(extended))
        selected = (*standard, *composite.profiles(extended))
    return {p: participants(p, dotnet_pq, providers, dotnet_slh, extended) for p in selected}


def coverage(checks, selected):
    """Count successful intact-document paths, including both co-signing orders."""
    passed = {c["name"] for c in checks if c["passed"]}
    counts = {}
    for profile, peers in selected.items():
        writers = peers
        if "+" in profile:
            writers += tuple(f"{a}-then-{b}" for a in peers for b in peers if a != b)
        paths = {f"signatures/{writer}/{profile}/intact/{reader}"
                 for writer in writers for reader in peers}
        counts[profile] = {"passed": len(paths & passed), "expected": len(paths)}
    return counts


def private_key_pairs(peers):
    """Bidirectional DCC.TS exchanges with each selected .NET provider."""
    for profile, readers in peers.items():
        if LIBRARY not in readers or "+" in profile:
            continue
        for provider in (NET, PORTABLE):
            if provider in readers:
                yield profile, provider, LIBRARY
                yield profile, LIBRARY, provider


def private_key_coverage(checks, peers):
    passed = {c["name"] for c in checks if c["passed"]}
    counts = {}
    for profile, writer, reader in private_key_pairs(peers):
        row = counts.setdefault(profile, {"expected": 0, "passed": 0})
        row["expected"] += 1
        row["passed"] += f"private-keys/{profile}/{writer}-to-{reader}/verified" in passed
    return counts


def private_key_rejections(run, check, writer, reader, batch):
    """Require these imports to fail without returning any key or signed XML."""
    # RSA encryption keys are shared across hash and padding profiles.
    other = {"p256": "p384", "p384": "p521", "p521": "p256",
             "ed25519": "ed448", "ed448": "ed25519",
             "ml-dsa-44": "ml-dsa-65", "ml-dsa-65": "ml-dsa-87", "ml-dsa-87": "ml-dsa-44"}
    wrong_password = {}
    wrong_profile = {}
    for profile, encoded in batch.items():
        if profile in other or profile in RSA:
            request = json.loads(encoded)
            request["password"] += "-incorrect"
            wrong_password[profile] = json.dumps(request)
        if profile in other:
            wrong_profile[other[profile]] = encoded

    original = {target: source for source, target in other.items()}
    for test, inputs in (("wrong-password", wrong_password), ("wrong-profile", wrong_profile)):
        if not inputs:
            continue
        for target, result in run(reader, inputs, "--import-key").items():
            profile = original[target] if test == "wrong-profile" else target
            rejected = set(result) == {"error"} and bool(result["error"])
            check(f"private-keys/{profile}/{writer}-to-{reader}/{test}", rejected,
                  "Expected private key import rejection")


def private_key_checks(run, check, source, peers):
    # Never include the request, encrypted PEM, tags or raw runner responses in check details.
    pairs = list(private_key_pairs(peers))
    for writer in dict.fromkeys(w for _, w, _ in pairs):
        targets = [(p, r) for p, w, r in pairs if w == writer]
        requests = {p: dict(password="µ-" + secrets.token_urlsafe(32),
                            challenge=base64.b64encode(secrets.token_bytes(32)).decode())
                    for p in dict.fromkeys(p for p, _ in targets)}
        exported = run(writer, {p: json.dumps(v) for p, v in requests.items()}, "--export-key")
        for reader in dict.fromkeys(r for _, r in targets):
            batch = {}
            for profile, target in targets:
                if reader != target:
                    continue
                original = exported[profile]
                name = f"private-keys/{profile}/{writer}-to-{reader}"
                valid = (original.get("pem") or "").startswith("-----BEGIN ENCRYPTED PRIVATE KEY-----")
                check(name + "/export", valid, "Encrypted PKCS#8 export failed")
                if valid:
                    batch[profile] = json.dumps(dict(**requests[profile], pem=original["pem"], xml=source))
            private_key_rejections(run, check, writer, reader, batch)
            verify = {}
            for profile, result in run(reader, batch, "--import-key").items():
                name = f"private-keys/{profile}/{writer}-to-{reader}"
                original = exported[profile]
                spki = original.get("spki")
                same_public = bool(spki) and spki == result.get("spki")
                same_private = bool(original.get("tag")) and secrets.compare_digest(original["tag"], result.get("tag", ""))
                rsa = profile in RSA or (profile in composite.REGISTRY and "-rsa" in profile)
                if (not same_private and rsa
                        and writer == LIBRARY and original.get("tag") and result.get("rsaInputTag")):
                    same_private = secrets.compare_digest(original["tag"], result["rsaInputTag"])
                    check(name + "/rsa-exponent-normalized", same_private, "Unexpected RSA input key")
                check(name + "/spki", same_public, "Imported key has a different public key")
                check(name + "/pkcs8", same_private, "PKCS#8 encoding changed during exchange")
                if same_public and same_private and result.get("xml"):
                    policy = HYBRID if profile in composite.REGISTRY else PQ
                    if profile in CLASSICAL or profile in RSA:
                        policy = ALL
                    verify[profile] = json.dumps(dict(profile=profile, xml=result["xml"], keys=[spki], policy=policy))
                else:
                    check(name + "/verified", False, "Private key import or signing failed")
            for profile, result in run(writer, verify, "--verify").items():
                check(f"private-keys/{profile}/{writer}-to-{reader}/verified", result.get("valid") is True,
                      "Exporter rejected XML signed with the imported key")


def prehash_spki(arc, raw):
    """DER SubjectPublicKeyInfo with absent parameters for a NIST signature algorithm."""
    def der(tag, data):
        size = len(data)
        length = size.to_bytes((size.bit_length() + 7) // 8, "big")
        if size >= 128:
            length = bytes([0x80 | len(length)]) + length
        return bytes([tag]) + length + data

    identifier = bytes.fromhex("300b06096086480165030403") + bytes([arc])
    return der(0x30, identifier + der(0x03, b"\x00" + raw))


def prehash_key_size(profile):
    if profile in HASH_ML:
        return ML_KEY_SIZES[HASH_ML[profile]]
    return int(profile.split("-")[4][:-1]) // 4


def hash_references(run, check, readers, profiles, vector_file):
    vectors = json.loads(Path(vector_file).read_text("utf8"))["tests"]
    batch = {}
    for profile in profiles:
        row = vectors[profile]
        spki = prehash_spki(PREHASH[profile], base64.b64decode(row["pk"], validate=True))
        batch[profile] = json.dumps(dict(**row, spki=base64.b64encode(spki).decode()))
    for reader in readers:
        for profile, result in run(reader, batch, "--kat").items():
            check(f"signatures/{reader}/{profile}/nist", result.get("valid") is True, result)
            check(f"signatures/{reader}/{profile}/missing-context", result.get("mismatch") is False, result)


def wrong_keys(keys, other):
    """For dual signatures also replace just one trusted key at a time."""
    yield "wrong-key", other
    if len(keys) == len(other) == 2:
        yield "wrong-key-0", [other[0], keys[1]]
        yield "wrong-key-1", [keys[0], other[1]]


def variants(profile, signed, other):
    """Emit the expected policy decision for each independent change."""
    xml, keys = signed["xml"], signed["keys"]
    yield "intact", xml, keys, ALL, False, True
    yield "post-quantum", xml, keys, PQ, False, profile not in CLASSICAL and profile not in RSA
    yield "require-hybrid", xml, keys, HYBRID, False, "+" in profile or profile in composite.REGISTRY
    for label, wrong in wrong_keys(keys, other["keys"]):
        yield label, xml, wrong, ALL, False, False
    if xml.count(">800.00<") != 1:
        raise ValueError("Signature fixture must contain one voltage reading")
    yield "changed-value", xml.replace(">800.00<", ">800.01<"), keys, ALL, False, False
    yield "changed-scale", xml.replace(">800.00<", ">800.0<"), keys, ALL, False, False

    # XML Signature Wrapping (XSW): move original payload into <ds:Object> and forge visible measurement,
    # or inject a duplicate <ds:Signature> block.
    xsw_doc = ET.fromstring(xml.encode())
    first_sig = xsw_doc.find(DS + "Signature")
    results_el = xsw_doc.find(DCC + "measurementResults")
    obj = ET.SubElement(first_sig, DS + "Object")
    obj.append(ET.fromstring(ET.tostring(results_el)))
    forged_xml = ET.tostring(xsw_doc, encoding="unicode").replace(">800.00<", ">800.01<", 1)
    yield "xsw-object-wrap", forged_xml, keys, ALL, False, False

    dup_doc = ET.fromstring(xml.encode())
    dup_doc.append(ET.fromstring(ET.tostring(dup_doc.find(DS + "Signature"))))
    yield "xsw-duplicate-signature", ET.tostring(dup_doc, encoding="unicode"), keys, ALL, False, False

    # Embedded <dsig11:DEREncodedKeyValue> verification & KeyInfo tampering
    key_doc = ET.fromstring(xml.encode())
    key_blocks = key_doc.findall(DS + "Signature")
    embedded_xml = xml
    for i, part in enumerate(profile.split("+")):
        if part not in RSA:
            continue
        # A .NET RSAKeyValue can coexist with a DER-encoded ML-DSA key.
        # Convert only the RSA block for the cross-reader embedded-key checks.
        key_info = key_blocks[i].find(DS + "KeyInfo")
        if key_info is not None and key_info.find(DS11 + "DEREncodedKeyValue") is not None:
            continue
        if key_info is None or key_info.find(f"{DS}KeyValue/{DS}RSAKeyValue") is None:
            raise ValueError("Missing embedded RSA public key")
        yield "rsa-keyvalue", xml, [], ALL, True, True
        key_info.replace(key_info.find(DS + "KeyValue"), ET.Element(DS11 + "DEREncodedKeyValue"))
        key_info.find(DS11 + "DEREncodedKeyValue").text = keys[i]
        embedded_xml = ET.tostring(key_doc, encoding="unicode")
    der_keys = key_doc.findall(f"{DS}Signature/{DS}KeyInfo/{DS11}DEREncodedKeyValue")
    if len(der_keys) == len(keys):
        yield "embedded-intact", embedded_xml, [], ALL, True, True
        if profile in PREHASH:
            raw = base64.b64decode(keys[0])[-prehash_key_size(profile):]
            arc = PREHASH[profile]
            # Both NIST prehash families are 15 arcs above the corresponding pure profiles.
            pure = prehash_spki(arc - 15, raw)
            der_keys[0].text = base64.b64encode(pure).decode()
            yield "pure-key-oid", ET.tostring(key_doc, encoding="unicode"), [], ALL, True, False
            if profile in HASH_ML:
                other_arc = 32 if arc == 34 else arc + 1
            else:
                # Switch SHA2 to SHAKE at the same security level and speed.
                other_arc = arc + 6 if arc < 41 else arc - 6
            prefix = "urn:oid:2.16.840.1.101.3.4.3."
            changed = xml.replace(prefix + str(arc), prefix + str(other_arc))
            yield "wrong-prehash-profile", changed, keys, ALL, False, False
        der_keys[0].text = other["keys"][0]
        yield "tampered-keyinfo", ET.tostring(key_doc, encoding="unicode"), [], ALL, True, False

    if profile in composite.REGISTRY:
        for variant, changed in composite.mutations(profile, xml):
            yield variant, changed, keys, ALL, False, False
    for i in range(len(keys)):
        doc = ET.fromstring(xml.encode())
        block = doc.findall(DS + "Signature")[i]
        value = block.find(DS + "SignatureValue")
        value.text = ("A" if value.text[0] != "A" else "B") + value.text[1:]
        yield f"changed-signature-{i}", ET.tostring(doc, encoding="unicode"), keys, ALL, False, False
        if "+" in profile:
            doc.remove(block)
            yield f"missing-part-{i}", ET.tostring(doc, encoding="unicode"), keys, HYBRID, False, False


def _xml_variants(source):
    aliases = source.replace("xmlns:dcc=", "xmlns:cert=").replace("dcc:", "cert:")
    aliases = aliases.replace("xmlns:si=", "xmlns:unit=").replace("si:", "unit:")
    default = source.replace("xmlns:dcc=", "xmlns=").replace("dcc:", "")
    commented = source.replace(">800.00<", ">800<!--comment-->.00<", 1)
    return {
        "prefix-default": default,
        "prefix-aliases": aliases,
        "comment-in-value": commented,
        "pretty-printed": source,
    }


def exercise(run, check, xsd, content, export, require_pq, extended=False, atomic_only=False, profile_filter=None):
    source = Path("vectors/certificate.xml").read_text("utf8")
    original = ET.fromstring(source.encode())
    if export:
        shutil.rmtree(Path("results/signatures"), ignore_errors=True)
    if profile_filter is not None:
        if profile_filter not in all_profiles(atomic_only):
            raise ValueError(f"Unknown profile {profile_filter!r}")
        dual = (profile_filter,) if "+" in profile_filter else ()
        atomic = (profile_filter,) if profile_filter in composite.REGISTRY else ()
    else:
        dual = () if atomic_only else hybrids(extended)
        atomic = composite.profiles(extended)
    capabilities = run(NET, dict.fromkeys(composite.REGISTRY, ""), "--providers")
    selected = select_providers(capabilities, extended)
    providers = {profile: selected[profile] for profile in atomic}
    probe = next(iter(composite.REGISTRY))
    unsupported = not capabilities[probe]["adapter"]
    dotnet_slh = capabilities[probe]["slh"]
    if unsupported:
        print("SKIP .NET ML-DSA unavailable. Running Node and portable composite tests.")
        if require_pq:
            check("signatures/provider", False, "MLDsa.IsSupported is false")

    kat_profiles = tuple(composite.REGISTRY) if profile_filter is None else atomic
    if kat_profiles:
        vectors = composite.reference_inputs()
        if extended:
            for profile in atomic:
                check(f"signatures/{profile}/portable", "portable" in providers[profile], providers[profile])
        composite.reference_checks(run, check, TS, vectors, kat_profiles)
        composite.reference_checks(run, check, LIBRARY, vectors, kat_profiles)
        composite.reference_checks(run, check, RUST, vectors, kat_profiles)
        for name, reader in PROVIDERS.items():
            available = [p for p in kat_profiles if name in selected[p]]
            composite.reference_checks(run, check, reader, vectors, available)
    if require_pq:
        core_targets = composite.CORE if profile_filter is None else tuple(p for p in atomic if p in composite.CORE)
        for profile in core_targets:
            check(f"signatures/{profile}/dotnet", "dotnet" in providers[profile], providers[profile])

    peers = matrix(extended, not unsupported, providers, atomic_only, dotnet_slh, profile_filter)
    private_key_checks(run, check, source, peers)
    for family, vector_file in ((HASH_ML, "vectors/hash-ml-dsa.json"), (HASH_SLH, "vectors/hash-slh-dsa.json")):
        selected_profiles = [p for p in peers if p in family]
        if selected_profiles:
            hash_references(run, check, peers[selected_profiles[0]], selected_profiles if profile_filter else family, vector_file)
    issued = {}
    for writer in (TS, LIBRARY, RUST, *PROVIDERS.values()):
        inputs = {p: source for p in peers if writer in peers[p]}
        for pair in dual:
            if writer in peers[pair]:
                inputs[f"first:{pair.split('+')[0]}"] = source
        issued[writer] = run(writer, inputs, "--sign")

    requests = {reader: {} for reader in issued}
    expected = {}

    def add(writer, profile, signed, other):
        name = f"signatures/{writer}/{profile}"
        if "xml" not in signed or "keys" not in signed:
            check(name + "/sign", False, signed)
            return
        xml = signed["xml"]
        doc = ET.fromstring(xml.encode())
        verdict = xsd.validate_tree(doc)
        check(name + "/xsd", verdict.is_valid, verdict.errors)
        blocks = doc.findall(DS + "Signature")
        count_ok = len(blocks) == len(signed["keys"]) == len(profile.split("+"))
        check(name + "/count", count_ok, "Unexpected number of signatures or keys")
        if not count_ok:
            return
        if profile in SLH or profile in PREHASH:
            if writer in (NET, PORTABLE):
                check(name + "/provider", signed.get("provider") == ("dotnet" if writer == NET else "portable"),
                      signed.get("provider"))
            embedded = blocks[0].findtext(DS + "KeyInfo/" + DS11 + "DEREncodedKeyValue")
            check(name + "/spki", embedded == signed["keys"][0], "Missing or inconsistent embedded public key")
        if profile in PREHASH:
            arc = PREHASH[profile]
            method = blocks[0].find(DS + "SignedInfo/" + DS + "SignatureMethod").get("Algorithm")
            check(name + "/method", method == f"urn:oid:2.16.840.1.101.3.4.3.{arc}", method)
            digest = blocks[0].find(DS + "SignedInfo/" + DS + "Reference/" + DS + "DigestMethod").get("Algorithm")
            check(name + "/reference-digest", digest == "http://www.w3.org/2001/04/xmlenc#sha512", digest)
            spki = base64.b64decode(signed["keys"][0], validate=True)
            size = prehash_key_size(profile)
            check(name + "/key-oid", len(spki) >= size and spki == prehash_spki(arc, spki[-size:]),
                  "Incorrect prehash key encoding")
            if profile in HASH_ML:
                length = len(base64.b64decode(blocks[0].findtext(DS + "SignatureValue"), validate=True))
                check(name + "/signature-length", length == ML_SIGNATURE_SIZES[arc], length)
        if profile in composite.REGISTRY:
            if writer in (NET, PORTABLE, LIBRARY):
                check(name + "/private-key-roundtrip", signed.get("privateKeyRoundTrip") is True,
                      "Reimported key does not match the original algorithm and public key")
            composite.envelope(check, name, profile, blocks[0], signed["keys"][0])
        for i, part in enumerate(profile.split("+")):
            if part in RSA or part in EDDSA or part in POST_QUANTUM:
                if part in POST_QUANTUM:
                    method = "http://www.w3.org/2026/08/xmldsig-more#" + part
                    digest = "sha256" if part == "ml-dsa-44" else "sha512"
                elif part in EDDSA:
                    method = "http://www.w3.org/2021/04/xmldsig-more#eddsa-" + part
                    digest = "sha256" if part == "ed25519" else "sha512"
                else:
                    date = "2007/05" if part.endswith("MGF1") else "2001/04"
                    method = f"http://www.w3.org/{date}/xmldsig-more#{part}"
                    digest = part.split("-")[1] if part.startswith("rsa-") else part.split("-")[0]
                namespace = "xmldsig-more" if digest == "sha384" else "xmlenc"
                info = blocks[i].find(DS + "SignedInfo")
                actual = info.find(DS + "SignatureMethod").get("Algorithm")
                reference = info.find(f"{DS}Reference/{DS}DigestMethod").get("Algorithm")
                label = f"{name}/{part}" if len(blocks) == 2 else name
                check(label + "/method", actual == method, actual)
                check(label + "/reference-digest", reference == f"http://www.w3.org/2001/04/{namespace}#{digest}", reference)
            if part in CLASSICAL or part in RSA:
                size = len(base64.b64decode(blocks[i].findtext(DS + "SignatureValue"), validate=True))
                check(name + "/signature-length", size == (384 if part in RSA else CLASSICAL[part]), size)
        for block in blocks:
            doc.remove(block)
        check(name + "/payload", content(doc) == content(original))
        if export:
            directory = Path("results/signatures")
            directory.mkdir(exist_ok=True)
            stem = directory / f"{writer}-{profile}"
            Path(str(stem) + ".xml").write_bytes(xml.encode())
            Path(str(stem) + ".spki.json").write_text(json.dumps(signed["keys"]), encoding="utf8")
        if "keys" not in other:
            check(name + "/other-key", False, "Missing independent public keys")
            return
        for variant, text, keys, policy, embedded, valid in variants(profile, signed, other):
            test = f"{name}/{variant}"
            expected[test] = valid
            request = json.dumps(dict(xml=text, profile=profile, keys=keys, policy=policy, embedded=embedded))
            for reader in ((NET,) if variant == "rsa-keyvalue" else peers[profile]):
                requests[reader][test] = request

    for profile, writers in peers.items():
        for writer in writers:
            peer = next(w for w in writers if w != writer)
            other = issued[peer][profile]
            add(writer, profile, issued[writer][profile], other)

    ordered = sorted({(a, b) for pair in dual for a in peers[pair] for b in peers[pair] if a != b})
    for writer, peer in ordered:
        pending = {}
        for pair in dual:
            if writer not in peers[pair] or peer not in peers[pair]:
                continue
            prefix = pair.split("+")[0]
            initial = issued[writer][f"first:{prefix}"]
            if "xml" not in initial:
                check(f"signatures/{writer}/first/{pair}", False, initial)
                continue
            pending[f"append:{pair}"] = initial["xml"]
        for name, second in run(peer, pending, "--sign").items():
            pair = name.removeprefix("append:")
            initial = issued[writer]["first:" + pair.split("+")[0]]
            if "keys" in second:
                second["keys"] = initial["keys"] + second["keys"]
            add(f"{writer}-then-{peer}", pair, second, issued[peer][pair])

    if profile_filter is None and not atomic_only:
        xml_inputs = {f"raw:p256#{label}": xml for label, xml in _xml_variants(source).items()}
        for writer in SIGNERS:
            for key, signed in run(writer, xml_inputs, "--sign").items():
                label = key.split("#", 1)[1]
                name = f"signatures/{writer}/xml-variant/{label}"
                if "xml" not in signed or "keys" not in signed:
                    check(name + "/sign", False, signed)
                    continue
                doc = ET.fromstring(signed["xml"].encode())
                verdict = xsd.validate_tree(doc)
                check(name + "/xsd", verdict.is_valid, verdict.errors)
                tampered = signed["xml"].replace("800", "801", 1)
                for suffix, payload, valid in (("intact", signed["xml"], True), ("tampered", tampered, False)):
                    test = f"{name}/{suffix}"
                    expected[test] = valid
                    req = json.dumps(dict(xml=payload, profile="p256", keys=signed["keys"], policy=ALL, embedded=False))
                    for reader in SIGNERS:
                        requests[reader][test] = req

    for reader, batch in requests.items():
        for test, result in run(reader, batch, "--verify").items():
            check(f"{test}/{reader}", result.get("valid") is expected[test], result)
            check_rust_trust(check, test, reader, result, expected[test])
    skipped = ["DCC.NET ML-DSA and hybrid"] if unsupported and not atomic_only else []
    return skipped, providers, peers


def check_rust_trust(check, test, reader, result, valid):
    """A matching embedded key proves integrity only, regardless of the policy."""
    if reader != RUST:
        return
    if valid:
        pinned = not test.endswith("/embedded-intact")
        check(f"{test}/{reader}/trust", result.get("authenticated") is pinned and
              result.get("integrity") is True and result.get("schemaValid") is True, result)
    elif test.endswith(("/post-quantum", "/require-hybrid", "/stripped-hybrid-component")):
        check(f"{test}/{reader}/policy-only", result.get("authenticated") is True and
              result.get("integrity") is True and result.get("policy") is False, result)
