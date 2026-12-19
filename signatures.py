"""Interoperate on intact signed XML. Only public SPKI bytes cross process boundaries."""
import base64
import json
from pathlib import Path

from lxml import etree as ET
import composite

DS = "{http://www.w3.org/2000/09/xmldsig#}"
NET, TS = "DCC.NET", "DCC.TS+Node"
CLASSICAL = {"p256": 64, "p384": 96, "p521": 132, "ed25519": 64, "ed448": 114}
POST_QUANTUM = ("ml-dsa-44", "ml-dsa-65", "ml-dsa-87")
ALL = "RequireAllPresentValid"
PQ = "RequirePostQuantum"
HYBRID = "RequireHybrid"


def hybrids(extended):
    if not extended:
        return ("p256+ml-dsa-65",)
    return tuple(f"{classic}+{pq}" for classic in CLASSICAL for pq in POST_QUANTUM)


def coverage(checks, extended, native_pq, atomic_only=False):
    """Count successful intact-document paths, including both co-signing orders."""
    passed = {c["name"] for c in checks if c["passed"]}
    counts = {}
    standard = () if atomic_only else (*CLASSICAL, *POST_QUANTUM, *hybrids(extended))
    for profile in (*standard, *composite.profiles(extended)):
        peers = (NET, TS) if native_pq or profile in CLASSICAL else (TS,)
        writers = peers
        if "+" in profile and native_pq:
            writers += (f"{NET}-then-{TS}", f"{TS}-then-{NET}")
        paths = {f"signatures/{writer}/{profile}/intact/{reader}"
                 for writer in writers for reader in peers}
        counts[profile] = {"passed": len(paths & passed), "expected": len(paths)}
    return counts


def variants(profile, signed, other):
    """Emit the expected policy decision for each independent change."""
    xml, keys = signed["xml"], signed["keys"]
    yield "intact", xml, keys, ALL, True
    yield "post-quantum", xml, keys, PQ, profile not in CLASSICAL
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


def exercise(run, check, xsd, content, export, require_pq, extended=False, atomic_only=False):
    source = Path("vectors/certificate.xml").read_text("utf8")
    original = ET.fromstring(source.encode())
    dual = () if atomic_only else hybrids(extended)
    atomic = composite.profiles(extended)
    profiles = atomic if atomic_only else (*CLASSICAL, *POST_QUANTUM, *dual, *atomic)
    first = {f"first:{pair.split('+')[0]}" for pair in dual}
    issued = {writer: run(writer, dict.fromkeys((*profiles, *sorted(first)), source), "--sign")
              for writer in (NET, TS)}
    unsupported = issued[NET][atomic[0]].get("unsupported", False)
    if unsupported:
        print("SKIP .NET ML-DSA provider unavailable. Running Node PQ tests.")
        if require_pq:
            check("signatures/provider", False, "MLDsa.IsSupported is false")

    vectors = composite.reference_inputs()
    composite.reference_checks(run, check, TS, vectors, composite.REGISTRY)
    if not unsupported:
        composite.reference_checks(run, check, NET, vectors, composite.REGISTRY)
    providers = {}
    for profile in atomic:
        result = issued[NET][profile]
        providers[profile] = ("unavailable" if unsupported else "adapter" if result.get("portable")
                              else "native" if "xml" in result else "error")
        if require_pq and profile in composite.CORE:
            check(f"signatures/{profile}/native", providers[profile] == "native", providers[profile])

    requests = {NET: {}, TS: {}}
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
            for reader in requests:
                if reader == NET and unsupported and profile not in CLASSICAL:
                    continue
                requests[reader][test] = request

    for writer, peer in ((NET, TS), (TS, NET)):
        fallback = (run(TS, dict.fromkeys((*POST_QUANTUM, *dual), source), "--sign")
                    if unsupported and writer == TS and not atomic_only else {})
        for profile in profiles:
            if unsupported and profile not in CLASSICAL:
                if writer == NET:
                    continue
                other = {"keys": [vectors[profile]["spki"]]} if profile in vectors else fallback[profile]
            else:
                other = issued[peer][profile]
            add(writer, profile, issued[writer][profile], other)
        if unsupported:
            continue
        pending = {}
        for pair in dual:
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
    return (["DCC.NET ML-DSA and hybrid"] if unsupported else []), providers
