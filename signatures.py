"""Interoperate on intact signed XML. Only public SPKI bytes cross process boundaries."""
import base64
import json
import shutil
from pathlib import Path

from lxml import etree as ET
import composite

DS = "{http://www.w3.org/2000/09/xmldsig#}"
NET, TS = "DCC.NET", "DCC.TS+Node"
LIBRARY = "DCC.TS"
SIGNERS = (NET, TS, LIBRARY)
ED_ADAPTER = "DCC.NET-EdAdapter"
PORTABLE = "DCC.NET-Portable"
ADAPTER = "DCC.NET-Adapter"
PROVIDERS = {"dotnet": NET, "portable": PORTABLE, "adapter": ADAPTER}
EDDSA = ("ed25519", "ed448")
CLASSICAL = {"p256": 64, "p384": 96, "p521": 132, "ed25519": 64, "ed448": 114}
POST_QUANTUM = ("ml-dsa-44", "ml-dsa-65", "ml-dsa-87")
RSA = ("rsa-sha256", "sha256-rsa-MGF1", "rsa-sha384", "rsa-sha512", "sha384-rsa-MGF1", "sha512-rsa-MGF1")
SLH = tuple(f"slh-dsa-{h}-{bits}{mode}" for h in ("sha2", "shake")
            for bits in (128, 192, 256) for mode in ("f", "s"))
ALL = "RequireAllPresentValid"
PQ = "RequirePostQuantum"
HYBRID = "RequireHybrid"


def hybrids(extended):
    if not extended:
        return ("p256+ml-dsa-65",)
    return tuple(f"{classic}+{pq}" for classic in CLASSICAL for pq in POST_QUANTUM)


def select_providers(capabilities, extended):
    selected = {}
    for profile, support in capabilities.items():
        names = [name for name in PROVIDERS if support[name]]
        selected[profile] = names if extended else names[:1]
    return selected


def standalone(extended):
    return (*CLASSICAL, *POST_QUANTUM, *(RSA if extended else RSA[:2]), *(SLH if extended else SLH[:1]))


def participants(profile, dotnet_pq, providers, dotnet_slh=True):
    if profile in composite.REGISTRY:
        return (TS, LIBRARY, *(PROVIDERS[name] for name in providers[profile]))
    if profile in RSA:
        return SIGNERS if profile == "rsa-sha256" else (TS, LIBRARY)
    if profile in SLH:
        return SIGNERS if dotnet_slh else (TS, LIBRARY)
    if profile.split("+")[0] in EDDSA:
        return (ED_ADAPTER, TS, LIBRARY) if dotnet_pq or profile in EDDSA else (TS, LIBRARY)
    return SIGNERS if dotnet_pq or profile in CLASSICAL else (TS, LIBRARY)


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
    return {p: participants(p, dotnet_pq, providers, dotnet_slh) for p in selected}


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


def variants(profile, signed, other):
    """Emit the expected policy decision for each independent change."""
    xml, keys = signed["xml"], signed["keys"]
    yield "intact", xml, keys, ALL, True
    yield "post-quantum", xml, keys, PQ, profile not in CLASSICAL and profile not in RSA
    yield "require-hybrid", xml, keys, HYBRID, "+" in profile or profile in composite.REGISTRY
    yield "wrong-key", xml, other["keys"], ALL, False
    if xml.count(">800.00<") != 1:
        raise ValueError("Signature fixture must contain one voltage reading")
    yield "changed-value", xml.replace(">800.00<", ">800.01<"), keys, ALL, False
    yield "changed-scale", xml.replace(">800.00<", ">800.0<"), keys, ALL, False
    if profile in composite.REGISTRY:
        for variant, changed in composite.mutations(profile, xml):
            yield variant, changed, keys, ALL, False
    for i in range(len(keys)):
        doc = ET.fromstring(xml.encode())
        block = doc.findall(DS + "Signature")[i]
        value = block.find(DS + "SignatureValue")
        value.text = ("A" if value.text[0] != "A" else "B") + value.text[1:]
        yield f"changed-signature-{i}", ET.tostring(doc, encoding="unicode"), keys, ALL, False
        if "+" in profile:
            doc.remove(block)
            yield f"missing-part-{i}", ET.tostring(doc, encoding="unicode"), keys, HYBRID, False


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
        for name, reader in PROVIDERS.items():
            available = [p for p in kat_profiles if name in selected[p]]
            composite.reference_checks(run, check, reader, vectors, available)
    if require_pq:
        core_targets = composite.CORE if profile_filter is None else tuple(p for p in atomic if p in composite.CORE)
        for profile in core_targets:
            check(f"signatures/{profile}/dotnet", "dotnet" in providers[profile], providers[profile])

    peers = matrix(extended, not unsupported, providers, atomic_only, dotnet_slh, profile_filter)
    issued = {}
    for writer in (TS, LIBRARY, ED_ADAPTER, *PROVIDERS.values()):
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
        if profile in composite.REGISTRY:
            if writer in (NET, PORTABLE, LIBRARY):
                check(name + "/private-key-roundtrip", signed.get("privateKeyRoundTrip") is True,
                      "Reimported key does not match the original algorithm and public key")
            composite.envelope(check, name, profile, blocks[0], signed["keys"][0])
        classical = profile.split("+")[0]
        if classical in CLASSICAL:
            size = len(base64.b64decode(blocks[0].findtext(DS + "SignatureValue"), validate=True))
            check(name + "/signature-length", size == CLASSICAL[classical], size)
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
        for variant, text, keys, policy, valid in variants(profile, signed, other):
            test = f"{name}/{variant}"
            expected[test] = valid
            request = json.dumps(dict(xml=text, profile=profile, keys=keys, policy=policy))
            for reader in peers[profile]:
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

    for reader, batch in requests.items():
        for test, result in run(reader, batch, "--verify").items():
            check(f"{test}/{reader}", result.get("valid") is expected[test], result)
    skipped = ["DCC.NET ML-DSA and hybrid"] if unsupported and not atomic_only else []
    if not dotnet_slh and not atomic_only:
        skipped.append("DCC.NET SLH-DSA")
    return skipped, providers, peers
