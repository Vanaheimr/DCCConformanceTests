"""D-SI 2.3.0 exchange. The source XML determines every field and effective row."""
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path

from lxml import etree as ET

from suite.schema import uncertainty_suite
from suite.schema.xsd_paths import differences, snapshot
from vectors import DCC, READINGS, SI, baseline, dsi_paths, generated, measurements, shared


def sources(extended, seed):
    for group, fixtures in (("measurement", measurements.fixtures), ("paths", dsi_paths.fixtures),
                            ("uncertainty", uncertainty_suite.fixtures)):
        for name, tree in fixtures():
            yield group + "/" + name, tree
    yield "paths/empty-shared", dsi_paths.empty_shared_region()
    doc = dict(dsi_paths.row_cases())["listMeasurementUncertaintyUnivariate-standardMU"]
    wrapper = doc.find(".//" + SI + "listMeasurementUncertaintyUnivariate")
    wrapper.remove(wrapper[0])
    dsi_paths.uncertainty(wrapper, "expandedMU")
    yield "paths/shared-expanded", doc
    for key, doc, valid in shared():
        if valid and (key in READINGS or key in {
            "labelled", "standard-mu", "interval-mu", "range", "complex", "polar",
            "constant", "list", "xml-list", "hybrid",
        }):
            yield "shared/" + key, doc

    for key, doc, valid in baseline(False):
        if valid and key in ("voltage-800.00", "expanded-uncertainty"):
            yield "shared/" + key, doc

    # Exercise XML escaping and exact text beyond JavaScript's safe integer range together.
    doc = deepcopy(dict(measurements.fixtures())["constant-qudt"])
    doc.find(".//" + SI + "label").text = "Δ < 1 & Ω > 0"
    doc.find(".//" + SI + "value").text = "-9007199254740993.000"
    yield "constant-escaped", doc
    for original_seed, index in ((58, 419), (59, 426)):
        yield f"regression/{original_seed}/{index}", generated.measurement(original_seed, index)
    for index in range(100, 200 if extended else 110):
        yield f"generated/{seed}/{index}", generated.measurement(seed, index)


def invalid():
    for group, fixtures in (("measurement", measurements.invalid_cases), ("paths", dsi_paths.invalid_cases)):
        for key, doc in fixtures():
            yield group + "/" + key, doc
    for key, doc, valid in baseline(False):
        if not valid and (key in ("missing-unit", "decimal-comma") or key.startswith("mut-")):
            yield "shared/" + key, doc


def effective_points(doc):
    """Expand source columns and resolve shared defaults without using adapter output."""
    def rows(node, parent=None):
        tag = ET.QName(node).localname
        if tag in ("hybrid", "list", "realList", "complexList"):
            for child in node:
                if child.tag in {SI + name for name in (
                    "real", "complex", "constant", "realInterval", "realIntervalXMLList", "list",
                    "realList", "complexList", "realListXMLList", "complexListXMLList",
                )}:
                    yield from rows(child, node)
            return
        suffix = "XMLList" if tag.endswith("XMLList") else ""
        if tag.startswith("realInterval"):
            kind = "interval"
            fields = [ET.QName(c).localname for c in node if c.tag.startswith(SI + "value")]
        elif tag.startswith("complex"):
            if node.find(SI + "valueReal" + suffix) is not None:
                kind, fields = "cartesian", ["valueReal" + suffix, "valueImag" + suffix]
            else:
                kind, fields = "polar", ["valueMagnitude" + suffix, "valuePhase" + suffix]
        else:
            kind, fields = ("constant" if tag == "constant" else "real"), ["value" + suffix]

        def metadata(name, index):
            candidates = [name] if name not in ("quantityType", "unitPid", "unitPhPid") else [
                name + vocab for vocab in ("QUDT", "SIDF")]
            for local in candidates:
                value = node.findtext(SI + local + suffix)
                if value is not None:
                    items = value.split() if suffix else [value]
                    return items[0] if len(items) == 1 else items[index]
            if parent is not None:
                for local in candidates:
                    value = parent.findtext(SI + "list" + local[0].upper() + local[1:])
                    if value is not None:
                        return value
                if name == "significantDigit":
                    return parent.findtext(SI + "listsignificantDigit")
            return None

        # A region attached to a whole list is joint. A region attached
        # directly to one complex point describes that point's two components.
        uncertainty, joint = None, None
        for owner in (node, parent):
            if owner is None:
                continue
            for child in owner:
                local = ET.QName(child).localname
                if local.startswith("measurementUncertaintyMultivariate"):
                    joint = ET.QName(child[0]).localname
                elif local.startswith(("ellipsoidalRegion", "rectangularRegion")):
                    if owner.tag == SI + "complex":
                        uncertainty = local
                    else:
                        joint = local
                elif local.startswith(("measurementUncertaintyUniv", "measurementUncertaintyBiv",
                                       "listMeasurementUncertainty", "listUnivariateUnc", "listBivariateUnc")):
                    if len(child) and not uncertainty:
                        uncertainty = ET.QName(child[0]).localname
                elif local.startswith(("expandedUnc", "coverageInterval")):
                    uncertainty = local
        columns = [node.findtext(SI + field).split() for field in fields]
        for i, values in enumerate(zip(*columns, strict=True)):
            yield [kind, values[0], values[1] if len(values) == 2 else None,
                   metadata("unit", i), metadata("unitPhase", i) if kind == "polar" else None,
                   metadata("significantDigit", i), metadata("quantityType", i), metadata("unitPid", i),
                   metadata("unitPhPid", i) if kind == "polar" else None, uncertainty, joint]

    for data in doc.findall(".//" + DCC + "result/" + DCC + "data"):
        for quantity in data.iter(DCC + "quantity"):
            for node in quantity:
                if node.tag.startswith(SI):
                    yield from rows(node)


def dsi_edges(schema, doc):
    # Only count payloads rebuilt by Rust, never preserved administrative or method XML.
    return {(state, edge) for path, state, edge in schema.trace(doc)
            if state.startswith("si:") and "/dcc:result/dcc:data/" in path and "/dcc:quantity/si:" in path}


def exercise(run, check, xsd, extended, export, seed, rust, peers, schema):
    originals = dict(sources(extended, seed))
    expected = {key: list(effective_points(doc)) for key, doc in originals.items()}
    reference = {key: snapshot(doc) for key, doc in originals.items()}
    inputs = {key: ET.tostring(doc, encoding="unicode") for key, doc in originals.items()}
    for key, doc in originals.items():
        verdict = xsd.validate_tree(doc)
        check(f"rust/dsi/source/{key}/xsd", verdict.is_valid and bool(expected[key]), verdict.errors)

    required = {(state, edge) for state, fields in schema.nodes.items()
                if state.startswith("si:") for edge in fields}
    coverage = {}

    def verify(path, results, reader):
        observed = set()
        output = {}
        for key, row in results.items():
            name = f"rust/dsi/{path}/{key}"
            if reader == rust:
                check(name + "/points", row.get("points") == expected[key], row.get("error", row.get("points")))
                check(name + "/identifier", row.get("id") == originals[key].findtext(".//" + DCC + "uniqueIdentifier"), key)
            if not row.get("xml") or row.get("valid") is False:
                check(name + "/parse", False, row.get("error", "missing or invalid XML"))
                continue
            try:
                tree = ET.fromstring(row["xml"].encode())
            except ET.XMLSyntaxError as exc:
                check(name + "/syntax", False, str(exc))
                continue
            verdict = xsd.validate_tree(tree)
            check(name + "/xsd", verdict.is_valid, verdict.errors)
            delta = next(differences(reference[key], snapshot(tree)), None)
            check(name + "/source", delta is None, delta)
            if delta is None and verdict.is_valid:
                observed.update(dsi_edges(schema, tree))
            output[key] = row["xml"]
        check(f"rust/dsi/{path}/coverage", observed == required, sorted(required - observed))
        coverage[path] = len(observed)
        return output

    rewritten = verify(rust, run(rust, inputs, "--quantities"), rust)
    invalid_xsd = dict(invalid())
    bad_counts = dict(uncertainty_suite.invalid_lengths())
    bad = invalid_xsd | bad_counts
    negative = {k: ET.tostring(doc, encoding="unicode") for k, doc in bad.items()}
    for key, tree in bad.items():
        verdict = xsd.validate_tree(tree)
        check(f"rust/dsi/source/{key}/negative-xsd", verdict.is_valid == (key in bad_counts), verdict.errors)
    for key, row in run(rust, negative, "--quantities").items():
        error = row.get("error", "")
        rejected = error == "Invalid column length" if key in bad_counts else error.startswith(("Invalid ", "Metrology:"))
        check(f"rust/dsi/{rust}/{key}/reject", rejected and "xml" not in row and "points" not in row, error)

    native = run(rust, rewritten, "--mcbor-dcc-encode")
    wires = {rust: {k: row["hex"] for k, row in native.items() if row.get("hex")}}
    for key, row in run(rust, negative, "--mcbor-dcc-encode").items():
        check(f"rust/dsi/{rust}/{key}/reject-binary", "error" in row and "hex" not in row, row.get("error"))
    for peer, other in (peers, peers[::-1]):
        outgoing = verify(peer, run(peer, inputs), peer)
        verify(f"{peer}->{rust}", run(rust, outgoing, "--quantities"), rust)
        verify(f"{rust}->{peer}", run(peer, rewritten), peer)

        # Retain the peer bridge and cross the binary boundary directly with Rust.
        encoded = run(peer, rewritten, "--mcbor-dcc-encode")
        wires[peer] = {k: row["hex"] for k, row in encoded.items() if row.get("hex")}
        decoded = run(other, wires[peer], "--mcbor-dcc-decode")
        path = f"{rust}->{peer}->mcbor->{other}"
        for key, row in encoded.items():
            wire = row.get("hex")
            check(f"rust/dsi/{path}/{key}/reencode", bool(wire) and decoded.get(key, {}).get("hex") == wire,
                  row.get("error", "missing or changed mCBOR-DCC"))
        restored = verify(path, decoded, other)
        verify(f"{path}->{rust}", run(rust, restored, "--quantities"), rust)

        for writer, reader in ((rust, peer), (peer, rust)):
            path = f"{writer}->mcbor->{reader}"
            decoded = run(reader, wires[writer], "--mcbor-dcc-decode")
            for key in originals:
                wire = wires[writer].get(key)
                row = decoded.get(key, {})
                check(f"rust/dsi/{path}/{key}/bytes", bool(wire) and row.get("valid") is True
                      and wire == row.get("hex") == wires[reader].get(key), row.get("error", native[key].get("error")))
            restored = verify(path, decoded, None)
            verify(f"{path}->points", run(rust, restored, "--quantities"), rust)

        for key, row in run(peer, negative).items():
            if key in bad_counts:
                rejected = row.get("error", "").startswith(("System.FormatException:", "DSIError:"))
            else:
                rejected = row.get("valid") is False
            check(f"rust/dsi/{peer}/{key}/reject", rejected and not row.get("xml"), row.get("error"))
    for key in originals:
        data = wires[peers[0]].get(key)
        check(f"rust/dsi/{rust}->{peers[0]}+{peers[1]}/{key}/bytes",
              bool(data) and data == wires[peers[1]].get(key), "writer mismatch")
    if export:
        Path("results/rust-quantities.json").write_text(json.dumps(
            dict(rust=rewritten, points=expected, hex=wires[peers[0]]), indent=2), encoding="utf8")
    counts = Counter(point[0] for rows in expected.values() for point in rows)
    return dict(documents=len(inputs), points=dict(counts), invalid=len(invalid_xsd),
                badColumns=len(bad_counts), edges=coverage)
