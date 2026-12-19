"""Interoperate on intact signed XML. Only public SPKI bytes cross process boundaries."""
import json
from pathlib import Path

from lxml import etree as ET

DS = "{http://www.w3.org/2000/09/xmldsig#}"
NET, TS = "DCC.NET", "DCC.TS+Node"
PROFILES = ("p256", "ml-dsa-44", "ml-dsa-65", "ml-dsa-87", "hybrid")
ALL = "RequireAllPresentValid"
PQ = "RequirePostQuantum"
HYBRID = "RequireHybrid"


def variants(profile, signed, other):
    """Emit the expected policy decision for each independent change."""
    xml, keys = signed["xml"], signed["keys"]
    yield "intact", xml, keys, ALL, True
    yield "post-quantum", xml, keys, PQ, profile != "p256"
    yield "require-hybrid", xml, keys, HYBRID, profile == "hybrid"
    yield "wrong-key", xml, other["keys"], ALL, False
    if xml.count(">800.00<") != 1:
        raise ValueError("Signature fixture must contain one voltage reading")
    yield "changed-value", xml.replace(">800.00<", ">800.01<"), keys, ALL, False
    yield "changed-scale", xml.replace(">800.00<", ">800.0<"), keys, ALL, False
    for i in range(len(keys)):
        doc = ET.fromstring(xml.encode())
        block = doc.findall(DS + "Signature")[i]
        value = block.find(DS + "SignatureValue")
        value.text = ("A" if value.text[0] != "A" else "B") + value.text[1:]
        yield f"changed-signature-{i}", ET.tostring(doc, encoding="unicode"), keys, ALL, False
        if profile == "hybrid":
            doc.remove(block)
            yield f"missing-part-{i}", ET.tostring(doc, encoding="unicode"), keys, HYBRID, False


def exercise(run, check, xsd, content, export, require_pq):
    source = Path("vectors/certificate.xml").read_text("utf8")
    original = ET.fromstring(source.encode())
    issued = {writer: run(writer, dict.fromkeys((*PROFILES, "first"), source), "--sign")
              for writer in (NET, TS)}
    unsupported = issued[NET]["ml-dsa-44"].get("unsupported", False)
    if unsupported:
        print("SKIP .NET ML-DSA provider unavailable. Running Node PQ tests and cross-platform ECDSA.")
        if require_pq:
            check("signatures/provider", False, "MLDsa.IsSupported is false")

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
        check(name + "/count", len(blocks) == len(signed["keys"]) == (2 if profile == "hybrid" else 1))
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
                if reader == NET and unsupported and profile != "p256":
                    continue
                requests[reader][test] = request

    for writer, peer in ((NET, TS), (TS, NET)):
        for profile in PROFILES:
            if unsupported and profile != "p256":
                if writer == NET:
                    continue
                other = run(TS, {profile: source}, "--sign")[profile]
            else:
                other = issued[peer][profile]
            add(writer, profile, issued[writer][profile], other)
        if unsupported:
            continue
        first = issued[writer]["first"]
        if "xml" not in first:
            check(f"signatures/{writer}/first", False, first)
            continue
        second = run(peer, {"append": first["xml"]}, "--sign")["append"]
        if "keys" in second:
            second["keys"] = first["keys"] + second["keys"]
        add(f"{writer}-then-{peer}", "hybrid", second, issued[peer]["hybrid"])

    for reader, batch in requests.items():
        for test, result in run(reader, batch, "--verify").items():
            check(f"{test}/{reader}", result.get("valid") is expected[test], result)
    return ["DCC.NET ML-DSA and hybrid"] if unsupported else []
