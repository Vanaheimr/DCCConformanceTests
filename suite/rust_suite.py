"""Native Rust interop for D-SI result quantities, scalar mCBOR-DCC and first-order GUM."""
from copy import deepcopy
from itertools import permutations
import json
import sys
from pathlib import Path

import cbor2
from lxml import etree as ET

from suite import rust_documents, rust_quantities
from suite.crypto.signatures import ALL, DS
from suite.metrology.domain_checks import gum_matches, metrology
from vectors import DCC, READINGS, SI, shared
from vectors.gum import vectors as gum_vectors
from vectors.schematron import scalar
from suite.schema.xsd_paths import snapshot

RUST = "DCC.RS"
PEERS = ("DCC.NET", "DCC.TS")


def executable():
    return Path("runners/rust/target/release") / ("dcc-rust-runner.exe" if sys.platform == "win32" else "dcc-rust-runner")


def readings():
    originals = {k: doc for k, doc, _ in shared() if k in READINGS or k == "standard-mu"}
    originals["expanded-mu"] = scalar(uncertainty="expanded")
    golden = json.loads(Path("vectors/mcbor.json").read_text("utf8"))
    if golden.keys() != READINGS.keys():
        raise ValueError("Scalar and CBOR vector IDs must match")
    # Tag 44252 [value, volt, no prefix, uncertainty]. Tag 4 preserves scale.
    # Standard u = 0.010 V, expanded U = 2 V with k = 2 and p = 0.95.
    for key, fields in {
        "standard-mu": [cbor2.CBORTag(4, [-2, 2000]), 5, 0, cbor2.CBORTag(4, [-3, 10])],
        "expanded-mu": [100, 5, 0, {1: 2, 2: 2, 3: cbor2.CBORTag(4, [-2, 95])}],
    }.items():
        golden[key] = cbor2.dumps(cbor2.CBORTag(44252, fields), canonical=True).hex()
    # A Tag 4 mantissa cannot carry the sign of zero. Construct the exact
    # fallback maps independently, including both endpoints of the scale range.
    for scale in range(29):
        key = f"negative-zero-{scale}"
        value = "-0" + ("." + "0" * scale if scale else "")
        originals[key] = scalar(value)
        golden[key] = cbor2.dumps(dict(dsi="real", unit=r"\volt", value=value), canonical=True).hex()
    originals["negative-zero-expanded"] = scalar("-0.00", uncertainty="expanded")
    expanded = dict(kind="expandedMU", valueExpandedMU=2, coverageFactor=2,
                    coverageProbability=cbor2.CBORTag(4, [-2, 95]))
    golden["negative-zero-expanded"] = cbor2.dumps(
        dict(dsi="real", unit=r"\volt", value="-0.00", uncertainty=expanded), canonical=True).hex()
    standard = deepcopy(originals["standard-mu"])
    standard.find(".//" + SI + "value").text = "-0.000"
    originals["negative-zero-standard"] = standard
    golden["negative-zero-standard"] = cbor2.dumps(
        dict(dsi="real", unit=r"\volt", value="-0.000",
             uncertainty=dict(kind="standardMU", valueStandardMU=cbor2.CBORTag(4, [-3, 10]))), canonical=True).hex()
    if golden.keys() != originals.keys():
        raise ValueError("Incomplete Rust reading corpus")
    return originals, golden


def signed_exchange(run, check):
    """Make each of the three peers an XML signer, COSE signer and final verifier."""
    source = Path("vectors/certificate.xml").read_text("utf8")
    original = snapshot(ET.fromstring(source.encode()))
    for writer, wrapper, reader in permutations((RUST, *PEERS)):
        path = f"rust/bridge/{writer}->{wrapper}->{reader}"
        inner = run(writer, {"ed25519": source}, "--sign")["ed25519"]
        if not inner.get("xml"):
            check(path + "/sign", False, inner)
            continue
        outer = run(wrapper, {"p256": inner["xml"]}, "--mcbor-sign")["p256"]
        if not outer.get("hex"):
            check(path + "/wrap", False, outer)
            continue
        request = dict(profile="p256", hex=outer["hex"], keys=outer["keys"], policy=ALL,
                       embedded=False, recover=True)
        decoded = run(reader, {"dcc": json.dumps(request)}, "--mcbor-verify")["dcc"]
        check(path + "/cose", decoded.get("valid") is True and decoded.get("xmlSigCount") == 1
              and bool(decoded.get("xml")), decoded.get("error"))
        if not decoded.get("xml"):
            continue
        xml = decoded["xml"]
        root = ET.fromstring(xml.encode())
        for block in root.findall(DS + "Signature"):
            root.remove(block)
        check(path + "/source", snapshot(root) == original)
        request = dict(profile="ed25519", keys=inner["keys"], policy=ALL, embedded=False)
        cases = {"intact": xml, "altered": xml.replace(">800.00<", ">800.01<")}
        batch = {name: json.dumps(dict(request, xml=data)) for name, data in cases.items()}
        for name, result in run(reader, batch, "--verify").items():
            check(f"{path}/xml/{name}", result.get("valid") is (name == "intact"), result)


def exercise(run, check, xsd, extended, export, seed, schema):
    signed_exchange(run, check)
    originals, golden = readings()
    docs = {key: ET.tostring(doc, encoding="unicode") for key, doc in originals.items()}
    expected = {}
    for key, doc in originals.items():
        verdict = xsd.validate_tree(doc)
        check(f"rust/source/{key}/xsd", verdict.is_valid, verdict.errors)
        real = doc.find(".//" + SI + "real")
        expected[key] = [real.findtext(SI + field) for field in ("value", "unit")]

    def verify(path, key, result, reader):
        if reader == RUST:
            identifier = originals[key].findtext(".//" + DCC + "uniqueIdentifier")
            check(path + "/model", result.get("id") == identifier and result.get("reading") == expected[key],
                  result.get("error", result.get("reading")))
            check(path + "/bytes", result.get("hex") == golden[key], result.get("hex"))
        else:
            check(path + "/valid", result.get("valid") is True, result.get("error"))
        try:
            doc = ET.fromstring(result.get("xml", "").encode())
        except ET.XMLSyntaxError as exc:
            check(path + "/syntax", False, result.get("error", exc))
            return
        verdict = xsd.validate_tree(doc)
        check(path + "/xsd", verdict.is_valid, verdict.errors)
        check(path + "/content", snapshot(doc) == snapshot(originals[key]), result["xml"])

    # Rust replaces the si:real subtree with its decoded mCBOR-DCC measurement.
    # Always compare the final document to the source, including unrelated metadata.
    for writer in (RUST, *PEERS):
        serialized = run(writer, docs, "--encode-reading") if writer == RUST else run(writer, docs)
        for key, result in serialized.items():
            verify(f"rust/{writer}/{key}", key, result, writer)
        xml = {k: r["xml"] for k, r in serialized.items() if r.get("xml")}
        encoded = serialized if writer == RUST else run(writer, docs, "--encode-reading")
        if writer != RUST:
            for key, result in encoded.items():
                check(f"rust/{writer}/{key}/bytes", result.get("hex") == golden[key], result)
        binary = {k: r["hex"] for k, r in encoded.items() if r.get("hex")}
        for reader in PEERS if writer == RUST else (RUST,):
            path = f"rust/{writer}->{reader}"
            outgoing = run(reader, xml, "--encode-reading") if reader == RUST else run(reader, xml)
            for key, result in outgoing.items():
                verify(f"{path}/{key}/xml", key, result, reader)
            for key, result in run(reader, binary, "--decode-reading").items():
                check(f"{path}/{key}/reading", result.get("reading") == expected[key], result)
                check(f"{path}/{key}/reencode", result.get("hex") == golden[key], result)
                if reader == RUST:
                    original = originals[key].find(".//" + SI + "real")
                    try:
                        decoded = ET.fromstring(result.get("xml", "").encode())
                        check(f"{path}/{key}/fragment", snapshot(decoded) == snapshot(original), result)
                    except ET.XMLSyntaxError as exc:
                        check(f"{path}/{key}/fragment", False, result.get("error", exc))

    # Only the sign changes. The uncertainty magnitude has a different XSD
    # lexical space from the signed measurement it qualifies.
    magnitudes = {}
    for key, value in (("unsigned", "0.000"), ("signed", "-0.000")):
        doc = deepcopy(originals["negative-zero-standard"])
        doc.find(".//" + SI + "valueStandardMU").text = value
        verdict = xsd.validate_tree(doc)
        check(f"rust/source/{key}-magnitude/xsd", verdict.is_valid == (key == "unsigned"), verdict.errors)
        magnitudes[key] = ET.tostring(doc, encoding="unicode")
    for reader in PEERS:
        for key, result in run(reader, magnitudes, "--validate").items():
            valid = key == "unsigned"
            check(f"rust/{reader}/{key}-magnitude/xsd", result.get("valid") is valid, result)
            if reader == "DCC.NET":
                check(f"rust/{reader}/{key}-magnitude/stream", result.get("streamValid") is valid, result)

    # Mutate only the value of the valid negative-zero-2 map.
    aliases = dict(plus="+0.00", nonzero="-0.01", padding="-00.0", space=" -0.0",
                   exponent="-0e00", newline="-0.00\n", scale="-0." + "0" * 29)
    malformed = {k: cbor2.dumps(dict(dsi="real", unit=r"\volt", value=v), canonical=True).hex()
                 for k, v in aliases.items()}
    for reader in (RUST, *PEERS):
        for key, result in run(reader, malformed, "--decode-reading").items():
            check(f"rust/{reader}/reject-zero-{key}", bool(result.get("error")) and
                  "reading" not in result and "hex" not in result, result)

    models = {k: (request, target) for k, request, target in gum_vectors(extended)}
    requests = {k: json.dumps(req) for k, (req, _) in models.items()}
    if export:
        inputs = dict(xml=docs, hex=golden, gum=requests)
        Path("results/rust.json").write_text(json.dumps(inputs, indent=2), encoding="utf8")
    for reader in (RUST, *PEERS):
        for key, result in run(reader, requests, "--gum").items():
            target = models[key][1]
            check(f"rust/gum/{reader}/{key}", gum_matches(result, target), (target, result))
    metrology(run, check, docs, readers=(RUST,))
    quantities = rust_quantities.exercise(run, check, xsd, extended, export, seed, RUST, PEERS, schema)
    documents = rust_documents.exercise(run, check, xsd, extended, export, RUST, PEERS, schema)
    return dict(readings=len(docs), gum=len(models), quantities=quantities, documents=documents)
