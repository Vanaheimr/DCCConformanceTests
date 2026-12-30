"""Native Rust interop for single D-SI readings and first-order GUM."""
import json
import sys
from pathlib import Path

import cbor2
from lxml import etree as ET

from domain_checks import gum_matches
from vectors import DCC, READINGS, SI, shared
from vectors.gum import vectors as gum_vectors
from vectors.schematron import scalar
from xsd_paths import snapshot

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
    if golden.keys() != originals.keys():
        raise ValueError("Incomplete Rust reading corpus")
    return originals, golden


def exercise(run, check, xsd, extended, export):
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

    # Rust replaces the si:real subtree with its decoded tag 44252 measurement.
    # Always compare the final document to the source, including unrelated metadata.
    for writer in (RUST, *PEERS):
        serialized = run(writer, docs, "--encode") if writer == RUST else run(writer, docs)
        for key, result in serialized.items():
            verify(f"rust/{writer}/{key}", key, result, writer)
        xml = {k: r["xml"] for k, r in serialized.items() if r.get("xml")}
        encoded = serialized if writer == RUST else run(writer, docs, "--encode")
        if writer != RUST:
            for key, result in encoded.items():
                check(f"rust/{writer}/{key}/bytes", result.get("hex") == golden[key], result)
        binary = {k: r["hex"] for k, r in encoded.items() if r.get("hex")}
        for reader in PEERS if writer == RUST else (RUST,):
            path = f"rust/{writer}->{reader}"
            outgoing = run(reader, xml, "--encode") if reader == RUST else run(reader, xml)
            for key, result in outgoing.items():
                verify(f"{path}/{key}/xml", key, result, reader)
            for key, result in run(reader, binary, "--decode").items():
                check(f"{path}/{key}/reading", result.get("reading") == expected[key], result)
                check(f"{path}/{key}/reencode", result.get("hex") == golden[key], result)
                if reader == RUST:
                    original = originals[key].find(".//" + SI + "real")
                    try:
                        decoded = ET.fromstring(result.get("xml", "").encode())
                        check(f"{path}/{key}/fragment", snapshot(decoded) == snapshot(original), result)
                    except ET.XMLSyntaxError as exc:
                        check(f"{path}/{key}/fragment", False, result.get("error", exc))

    models = {k: (request, target) for k, request, target in gum_vectors(extended)}
    requests = {k: json.dumps(req) for k, (req, _) in models.items()}
    if export:
        inputs = dict(xml=docs, hex=golden, gum=requests)
        Path("results/rust.json").write_text(json.dumps(inputs, indent=2), encoding="utf8")
    for reader in (RUST, *PEERS):
        for key, result in run(reader, requests, "--gum").items():
            target = models[key][1]
            check(f"rust/gum/{reader}/{key}", gum_matches(result, target), (target, result))
    return dict(readings=len(docs), gum=len(models))
