"""Cross-language mCBOR-DCC v1 documents. Expected bytes never come from a runner."""
import json
from pathlib import Path

import cbor2
from lxml import etree as ET

from suite import golden
from suite.crypto.mcbor_suite import _unsigned_nondeterministic_mutations

PROFILE = json.loads(Path("vectors/mcbor-dcc-v1.json").read_bytes())
VOLTAGE = bytes.fromhex(PROFILE["replace"])


def vectors():
    """Replace one complete CBOR item, without changing any container lengths."""
    base = next(d for d in golden.load_manifest()["documents"] if d["id"] == PROFILE["base"])
    raw = (golden.ROOT / base["mcbor"]).read_bytes()
    source = (golden.ROOT / base["canonical"]).read_bytes().decode()
    if raw.count(VOLTAGE) != 1 or source.count("800.00") != 1 or source.count(r"\volt") != 1:
        raise ValueError("The voltage anchor must be unique")
    for case in PROFILE["cases"] + PROFILE["representations"]:
        key = "wire/" + case["id"]
        xml = source.replace("800.00", case["value"]).replace(r"\volt", case["unit"])
        yield key, xml, raw.replace(VOLTAGE, bytes.fromhex(case["hex"])), case.get("writer")


def mutations(raw):
    """Change one property of the valid voltage payload at a time."""
    yield from _unsigned_nondeterministic_mutations(raw.hex())
    yield "missing-tag", raw[3:].hex()
    yield "wrong-tag", (bytes.fromhex("d9d9f6") + raw[3:]).hex()
    yield "indefinite-root", (raw[:3] + b"\xbf" + raw[4:] + b"\xff").hex()
    yield "truncated", raw[:-1].hex()
    root = dict(cbor2.loads(raw))
    for label, change in (
        ("wrong-format", {"format": "mCBOR-XXX"}),
        ("wrong-version", {"formatVersion": 2}),
        ("wrong-schema", {"schemaVersion": "3.4.0"}),
        ("missing-body", {"measurementResults": None}),
        ("invalid-signature", {"xmlSignatures": ["<other/>"]}),
    ):
        yield label, (golden.SELF_DESCRIBED + golden.encode(root | change)).hex()
    for label, token in (("plus-zero", "+0.00"), ("leading-zero", "-00.0"),
                         ("nonzero", "-0.01"), ("excess-scale", "-0." + "0" * 29)):
        reading = golden.encode({"dsi": "real", "value": token, "unit": "\\volt"})
        yield label, raw.replace(VOLTAGE, reading).hex()


def boundaries(run, check, xsd, rust, peers, raw):
    # The two area encodings have identical XML. Only the dedicated unit is
    # emitted by Rust. The product form must survive import byte for byte.
    for key, xml, wire, writer in vectors():
        if writer is None:
            continue
        verdict = xsd.validate_tree(ET.fromstring(xml.encode()))
        check(f"rust/mcbor/{key}/xsd", verdict.is_valid, verdict.errors)
        for peer in ([writer] if key == "wire/area-product" else [writer, rust]):
            encoded = run(peer, {key: xml}, "--mcbor-dcc-encode")[key]
            golden.compare(check, f"rust/mcbor/{peer}/{key}/encode", wire, bytes.fromhex(encoded.get("hex", "")))
        for reader in (writer, rust):
            decoded = run(reader, {key: wire.hex()}, "--mcbor-dcc-decode")[key]
            path = f"rust/mcbor/frozen->{reader}/{key}"
            check(path + "/valid", decoded.get("valid") is True, decoded.get("error"))
            golden.compare(check, path + "/decode", wire, bytes.fromhex(decoded.get("hex", "")))
            golden.compare(check, path + "/xml", xml.encode(), decoded.get("xml", "").encode(), xml=True)
    bad = dict(mutations(raw))
    for reader in (rust, *peers):
        for key, row in run(reader, bad, "--mcbor-dcc-decode").items():
            check(f"rust/mcbor/reject/{reader}/{key}", bool(row.get("error")) or row.get("valid") is False,
                  row.get("errors", "accepted invalid payload"))
    return len(bad)


def exchange(run, check, xsd, rust, peers, inputs, canonical, verify, encoded, frozen, export):
    encoded[rust] = run(rust, inputs, "--mcbor-dcc-encode")
    wires = {peer: {k: row["hex"] for k, row in rows.items() if row.get("hex")} for peer, rows in encoded.items()}
    for key in inputs:
        name = f"rust/mcbor/{rust}/{key}"
        row = encoded[rust][key]
        raw = bytes.fromhex(wires[rust].get(key, ""))
        check(name + "/encode", bool(raw) and row.get("valid") is True, row.get("error"))
        if raw:
            golden.compare(check, name + "/cbor2", golden.SELF_DESCRIBED + golden.encode(cbor2.loads(raw)), raw)
        golden.compare(check, name + "/xml", canonical.get(key, "").encode(), row.get("xml", "").encode(), xml=True)
        for peer in peers:
            golden.compare(check, name + "/bytes/" + peer, bytes.fromhex(wires[peer].get(key, "")), raw)
        if key in frozen:
            golden.compare(check, name + "/golden", frozen[key], raw)

    for writer, reader in [(rust, rust)] + [(a, b) for p in peers for a, b in ((rust, p), (p, rust))]:
        path = f"mcbor/{writer}->{reader}"
        decoded = run(reader, wires[writer], "--mcbor-dcc-decode")
        for key in inputs:
            row = decoded.get(key, {})
            name = f"rust/document/{path}/{key}"
            check(name + "/valid", row.get("valid") is True, row.get("error", "missing document"))
            golden.compare(check, name + "/bytes", bytes.fromhex(wires[writer].get(key, "")),
                           bytes.fromhex(row.get("hex", "")))
        verify(path, decoded, None, canonical)
    if export:
        Path("results/rust-mcbor.json").write_text(json.dumps(wires[rust]), encoding="utf8")
    invalid = boundaries(run, check, xsd, rust, peers, frozen["golden/voltage"])
    return dict(documents=len(inputs), golden=len(frozen) + len(PROFILE["representations"]), invalid=invalid)
