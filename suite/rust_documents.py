"""Offline XSD and complete DCC model exchange with a source-based oracle."""
from itertools import chain
import json
from pathlib import Path

from lxml import etree as ET

from suite import golden, rust_mcbor
from suite.crypto.signatures import DS
from suite.schema import path_suite
from suite.schema.xsd_paths import HINT, differences, snapshot
from vectors import (DCC, baseline, dcc_paths, dsi_paths, lexical, measurements,
                     mutations, shared, xmldsig_paths)


def validation_cases(extended):
    yield from chain(baseline(extended), shared(), mutations(extended), lexical())
    for corpus in (measurements, dsi_paths, dcc_paths, xmldsig_paths):
        for key, doc in corpus.invalid_cases():
            yield corpus.__name__ + "/" + key, doc, False


def projection(tree):
    return dict(id=tree.findtext(DCC + "administrativeData/" + DCC + "coreData/" + DCC + "uniqueIdentifier"),
                groups=len(tree.findall(DCC + "measurementResults/" + DCC + "measurementResult")),
                schemaLocation=tree.get(HINT), reportTitle=tree.find(DCC + "reportTitle") is not None,
                comment=tree.find(DCC + "comment") is not None, document=tree.find(DCC + "document") is not None)


def edit_cases(inputs):
    for key in ("golden/voltage", "golden/attachment", "golden/calibration-curve"):
        request = dict(xml=inputs[key], id="Δ & Ω <42>", name="Indication ± 0.000", file="Prüfung.txt")
        tree = ET.fromstring(inputs[key].encode())
        tree.find(DCC + "administrativeData/" + DCC + "coreData/" + DCC + "uniqueIdentifier").text = request["id"]
        tree.find(DCC + "measurementResults/" + DCC + "measurementResult/" + DCC + "name/" + DCC + "content").text = request["name"]
        attachment = tree.find(DCC + "document/" + DCC + "fileName")
        if attachment is not None:
            attachment.text = request["file"]
        yield key, json.dumps(request), tree


def edits(run, check, xsd, inputs, rust, peers):
    expected = {}
    requests = {}
    for key, request, tree in edit_cases(inputs):
        requests[key] = request
        expected[key] = snapshot(tree)
        verdict = xsd.validate_tree(tree)
        check(f"rust/edit/source/{key}/xsd", verdict.is_valid, verdict.errors)
    written = run(rust, requests, "--edit-document")
    xml = {k: row["xml"] for k, row in written.items() if row.get("xml")}
    for reader in (rust, *peers):
        path = rust if reader == rust else f"{rust}->{reader}"
        rows = written if reader == rust else run(reader, xml, "--mcbor-dcc-encode")
        for key, row in rows.items():
            name = f"rust/edit/{path}/{key}"
            if not row.get("xml"):
                check(name + "/read", False, row.get("error"))
                continue
            doc = ET.fromstring(row["xml"].encode())
            verdict = xsd.validate_tree(doc)
            check(name + "/xsd", verdict.is_valid, verdict.errors)
            delta = next(differences(expected[key], snapshot(doc)), None)
            check(name + "/source", delta is None, delta)
            if reader != rust:
                golden.compare(check, name + "/canonical", xml[key].encode(), row["xml"].encode(), xml=True)


def exercise(run, check, xsd, extended, export, rust, peers, schema):
    valid, cases = {}, {}
    for key, tree, expected in validation_cases(extended):
        if key in cases:
            raise ValueError(f"Duplicate validation case {key}")
        actual = xsd.validate_tree(tree)
        if expected is not None:
            check(f"rust/xsd/source/{key}", actual.is_valid == expected, actual.errors)
        cases[key] = ET.tostring(tree, encoding="unicode")
        valid[key] = actual.is_valid if expected is None else expected
    for key, row in run(rust, cases, "--validate").items():
        check(f"rust/xsd/{rust}/{key}", row.get("valid") is valid[key], row)
    negatives = {k: xml for k, xml in cases.items() if not valid[k]}
    for key, row in run(rust, negatives, "--document").items():
        check(f"rust/document/{rust}/{key}/reject", "xml" not in row and bool(row.get("error")), row)

    positives = {k: xml for k, xml in cases.items() if valid[k] and not k.startswith("lexical-")}
    inputs = dict(path_suite.sources(positives))
    frozen_wire = {"golden/" + d["id"]: (golden.ROOT / d["mcbor"]).read_bytes()
                   for d in golden.load_manifest()["documents"]}
    for key, xml, raw, writer in rust_mcbor.vectors():
        if writer is None:
            inputs[key] = xml
            frozen_wire[key] = raw
    inputs["wire/mixed"] = inputs["wire/energy"].replace(
        "</dcc:digitalCalibrationCertificate>",
        '<dcc:comment><x:test xmlns:x="urn:t">left &amp; <![CDATA[<&>]]>right<!--ok--><x:m/></x:test>'
        '</dcc:comment></dcc:digitalCalibrationCertificate>')
    edits(run, check, xsd, inputs, rust, peers)
    trees = {k: ET.fromstring(xml.encode()) for k, xml in inputs.items()}
    reference = {k: snapshot(tree) for k, tree in trees.items()}
    required = {(state, edge) for state, fields in schema.nodes.items() for edge in fields}
    frozen = {"golden/" + d["id"]: (golden.ROOT / d["canonical"]).read_bytes()
              for d in golden.load_manifest()["documents"]}
    coverage = {}
    for key, tree in trees.items():
        verdict = xsd.validate_tree(tree)
        check(f"rust/document/source/{key}/xsd", verdict.is_valid, verdict.errors)

    def verify(path, rows, reader, canonical):
        reached = set()
        output = {}
        for key, row in rows.items():
            name = f"rust/document/{path}/{key}"
            if not row.get("xml") or row.get("valid") is False:
                check(name + "/read", False, row.get("error", "missing or invalid XML"))
                continue
            xml = row["xml"]
            try:
                restored = ET.fromstring(xml.encode())
            except ET.XMLSyntaxError as exc:
                check(name + "/syntax", False, str(exc))
                continue
            verdict = xsd.validate_tree(restored)
            check(name + "/xsd", verdict.is_valid, verdict.errors)
            delta = next(differences(reference[key], snapshot(restored)), None)
            check(name + "/source", delta is None, delta)
            if verdict.is_valid and delta is None:
                reached.update((state, edge) for _, state, edge in schema.trace(restored))
            if reader == rust:
                expected = projection(trees[key])
                check(name + "/body", all(row.get(k) == v and k in row for k, v in expected.items()), expected)
                signatures = trees[key].findall(DS + "Signature")
                blocks = row.get("signatures", [])
                check(name + "/signatures", len(blocks) == len(signatures) and
                      all(block in inputs[key] and block in xml for block in blocks), len(blocks))
            if key in frozen:
                golden.compare(check, name + "/golden", frozen[key], xml.encode(), xml=True)
            if canonical is not None:
                golden.compare(check, name + "/canonical", canonical.get(key, "").encode(), xml.encode(), xml=True)
            output[key] = xml
        check(f"rust/document/{path}/coverage", reached == required, sorted(required - reached))
        coverage[path] = len(reached)
        return output

    written = verify(rust, run(rust, inputs, "--document"), rust, None)
    verify(f"{rust}->{rust}", run(rust, written, "--document"), rust, written)
    encoded = {}
    for peer in peers:
        # The peers expose the profile's canonical XML alongside the mCBOR bytes.
        encoded[peer] = run(peer, inputs, "--mcbor-dcc-encode")
        outgoing = verify(peer, encoded[peer], peer, written)
        verify(f"{peer}->{rust}", run(rust, outgoing, "--document"), rust, written)
        verify(f"{rust}->{peer}", run(peer, written, "--mcbor-dcc-encode"), peer, written)

    mcbor = rust_mcbor.exchange(run, check, xsd, rust, peers, inputs, written, verify, encoded, frozen_wire, export)
    if export:
        Path("results/rust-documents.json").write_text(json.dumps(written), encoding="utf8")
    return dict(documents=len(inputs), golden=len(frozen), xsd=len(cases), invalid=len(negatives),
                edges=coverage, mcbor=mcbor)
