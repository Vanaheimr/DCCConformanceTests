"""Trace information preservation back to the original XML, independently of both peers."""
import json
from collections import defaultdict
from pathlib import Path

from lxml import etree as ET

from suite import golden
from suite.schema import uncertainty_suite
from vectors import dcc_paths, dsi_paths, measurements, xmldsig_paths
from suite.crypto.signatures import ALL, DS, LIBRARY, NET
from suite.schema.xsd_paths import Schema, differences, snapshot

ENGINES = ("chromium", "firefox", "webkit")


def sources(positives):
    yield from positives.items()
    for key, tree in dcc_paths.fixtures():
        yield "dcc/" + key, ET.tostring(tree, encoding="unicode")
    for key, tree in measurements.fixtures():
        yield "measurement/" + key, ET.tostring(tree, encoding="unicode")
    for key, tree in dsi_paths.fixtures():
        yield "dsi/" + key, ET.tostring(tree, encoding="unicode")
    yield "dsi/empty-shared", ET.tostring(dsi_paths.empty_shared_region(), encoding="unicode")
    for key, xml in xmldsig_paths.fixtures():
        yield "xmldsig/" + key, xml
    for item in golden.load_manifest()["documents"]:
        yield "golden/" + item["id"], (golden.ROOT / item["input"]).read_bytes().decode()
    for key, tree in uncertainty_suite.fixtures():
        yield "uncertainty/" + key, ET.tostring(tree, encoding="unicode")


def exercise(run, check, xsd, export, positives, ptb, folder):
    schema = Schema(ptb, folder)
    observed = defaultdict(list)
    reached = set()
    inputs, reference, cases, losses = {}, {}, {}, {}
    for key, xml in sources(positives):
        doc = ET.fromstring(xml.encode())
        verdict = xsd.validate_tree(doc)
        check("paths/source/" + key, verdict.is_valid, verdict.errors)
        if not verdict.is_valid:
            continue
        inputs[key] = xml
        reference[key] = snapshot(doc)
        cases[key] = {}
        for path, state, edge in set(schema.trace(doc)):
            observed[path].append(key)
            reached.add((state, edge))

    baseline = set(Path("vectors/xsd-coverage.txt").read_text("utf8").splitlines())
    missing = sorted(baseline - observed.keys())
    check("paths/minimum-coverage", not missing, missing)

    def result(key, channel, passed, detail):
        cases[key][channel] = passed
        check(f"paths/{channel}/{key}", passed, detail)
        if not passed:
            losses.setdefault(key, {})[channel] = detail

    def compare(key, channel, xml, signed=False):
        try:
            doc = ET.fromstring(xml.encode())
            if signed:
                added = doc.findall(DS + "Signature")
                if len(added) != 1:
                    raise ValueError("Expected exactly one new enveloped signature")
                doc.remove(added[0])
            delta = list(differences(reference[key], snapshot(doc)))
            verdict = xsd.validate_tree(doc)
            result(key, channel, not delta and verdict.is_valid, delta or str(verdict.errors))
        except (ET.XMLSyntaxError, ValueError) as exc:
            result(key, channel, False, str(exc))

    invalid = {k: ET.tostring(doc, encoding="unicode")
               for corpus in (measurements, dsi_paths, dcc_paths, xmldsig_paths) for k, doc in corpus.invalid_cases()}
    for key, xml in invalid.items():
        check("paths/invalid/xsd/" + key, not xsd.validate_tree(ET.fromstring(xml.encode())).is_valid,
              "Structural mutation passed the reference XSD")

    browser = {}
    for writer, reader in ((NET, LIBRARY), (LIBRARY, NET)):
        for key, row in run(writer, invalid, "--validate").items():
            check("paths/invalid/" + writer + "/" + key, row.get("valid") is False and
                  (writer != NET or row.get("streamValid") is False), row)
        model = run(writer, inputs)
        encoded = run(writer, inputs, "--mcbor-dcc-encode")
        wires = {k: row["hex"] for k, row in encoded.items() if row.get("hex")}
        decoded = run(reader, wires, "--mcbor-dcc-decode")
        unsigned = {}
        for key, row in model.items():
            read = bool(row.get("xml")) and row.get("valid") is True
            result(key, writer + "/read", read, row.get("error", "Rejected source"))
            if read:
                compare(key, writer + "/write", row["xml"])
                if ET.fromstring(inputs[key].encode()).find(DS + "Signature") is None:
                    unsigned[key] = row["xml"]
            if encoded[key].get("xml"):
                compare(key, writer + "/canonical", encoded[key]["xml"])
            else:
                result(key, writer + "/canonical", False, encoded[key].get("error", "Missing canonical XML"))
            restored = decoded.get(key, {})
            channel = writer + "/mCBOR"
            if restored.get("xml") and restored.get("hex") == wires[key] and restored.get("valid", True):
                compare(key, channel, restored["xml"])
            else:
                result(key, channel, False, restored.get("error") or encoded[key].get("error") or "Wire mismatch")
            if writer == LIBRARY and key.startswith(("measurement/", "dsi/", "dcc/", "xmldsig/")):
                other = browser.get(key, {})
                result(key, "differential", bool(other) and other["hex"] == wires.get(key)
                       and other["xml"] == encoded[key].get("xml"), "Canonical XML or mCBOR bytes differ")
            if writer == NET and key in wires and encoded[key].get("xml"):
                browser[key] = dict(input=inputs[key], xml=encoded[key]["xml"], hex=wires[key])

        for label, field, prefix, sign, verify, documents in (
            ("XMLDSig", "xml", "raw:p256#", "--sign", "--verify", unsigned),
            ("COSE", "hex", "p256#", "--mcbor-sign", "--mcbor-verify", inputs),
        ):
            channel = writer + "/" + label
            issued = run(writer, {prefix + k: v for k, v in documents.items()}, sign)
            requests = {}
            for name, row in issued.items():
                key = name.removeprefix(prefix)
                if row.get(field) and row.get("keys"):
                    requests[key] = json.dumps({field: row[field], "profile": "p256", "keys": row["keys"],
                                                "policy": ALL, "embedded": False})
                else:
                    result(key, channel, False, row.get("error", "Signing failed"))
            for key, row in run(reader, requests, verify).items():
                signed = label == "XMLDSig"
                xml = issued[prefix + key]["xml"] if signed else row.get("xml")
                if xml and row.get("valid") is True:
                    compare(key, channel, xml, signed)
                else:
                    result(key, channel, False, row.get("error", "Verification failed"))

    gaps = {state: sorted(edge for edge in edges if (state, edge) not in reached)
            for state, edges in schema.nodes.items()}
    def require_complete(namespace, label):
        states = [state for state in schema.nodes if state.startswith(namespace + ":")]
        total = sum(len(schema.nodes[state]) for state in states)
        missing = {state: gaps[state] for state in states if gaps[state]}
        check(f"paths/{label}-complete", bool(total) and not missing, missing)
        return total, total - sum(map(len, missing.values()))

    si_edges, reached_si = require_complete("si", "dsi")
    dcc_edges, reached_dcc = require_complete("dcc", "dcc")
    ds_edges, reached_ds = require_complete("ds", "xmldsig")
    remaining = {state: fields for state, fields in gaps.items() if fields}
    check("paths/schema-complete", len(reached) == 839 and not remaining, remaining)
    summary = dict(documents=len(inputs), mutations=len(invalid), observedPaths=len(observed), simplePaths=schema.path_count(),
                   edges=sum(map(len, schema.nodes.values())), reachedEdges=len(reached), failures=len(losses),
                   dsiEdges=si_edges, reachedDsiEdges=reached_si,
                   dccEdges=dcc_edges, reachedDccEdges=reached_dcc,
                   xmldsigEdges=ds_edges, reachedXmldsigEdges=reached_ds)
    channels = [peer + "/" + mode for peer in (NET, LIBRARY)
                for mode in ("read", "write", "canonical", "mCBOR", "XMLDSig", "COSE")]
    report = dict(summary=summary, schema=schema.nodes, gaps=remaining,
                  missingBaseline=missing, paths=dict(sorted(observed.items())), channels=channels + ["differential", *ENGINES], cases=cases, losses=losses)
    Path("results/xsd-paths.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    if export:
        Path("results/path-invalid.json").write_text(json.dumps(invalid), encoding="utf8")
        Path("results/path-browser.json").write_text(json.dumps(browser), encoding="utf8")
    return summary
