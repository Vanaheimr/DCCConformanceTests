"""Check the original D-SI fields independently of the two model writers."""
import json
from pathlib import Path

from lxml import etree as ET

from suite.crypto.signatures import ALL, LIBRARY, NET
from vectors import SI
from vectors.schematron import relative, scalar, si, table


def fixtures():
    for kind in ("legacy", "expanded"):
        yield kind + "-scalar", relative(scalar("10", uncertainty=kind), "0.2", legacy=True)
    doc = scalar("10")
    v = si(doc.find(".//" + SI + "real"), "coverageInterval")
    for name, value in [("standardUnc", "0.2"), ("intervalMin", "9.6"), ("intervalMax", "10.4"),
                        ("coverageProbability", "0.95"), ("distribution", "normal")]:
        si(v, name, value)
    yield "legacy-interval-scalar", doc
    for kind in ("legacy", "legacy-interval", "standard", "expanded", "interval"):
        doc = table(kind=kind, magnitudes="0.1 0.1 0.1")
        yield kind + "-list", doc
        if not kind.startswith("legacy"):
            doc = table(kind=kind, magnitudes="0.1 0.1 0.1")
            container = doc.find(".//" + SI + "distributionXMLList").getparent()
            si(container, "distrParameter1XMLList", "0.2")
            si(container, "distrParameter2XMLList", "0.4")
            si(container, "degreesOfFreedomXMLList", "10")
            yield kind + "-params", doc
    yield "interval-shared", table(kind="interval")


    for kind in ("legacy", "legacy-interval", "expanded", "interval", "standard"):
        doc = table(kind=kind, magnitudes="0.100")
        dist = doc.find(".//" + SI + "distributionXMLList")
        dist.text = "normal rectangular triangular"
        if not kind.startswith("legacy"):
            si(dist.getparent(), "distrParameter1XMLList", "0.01 0.020 0.03")
            si(dist.getparent(), "distrParameter2XMLList", "0.400")
            si(dist.getparent(), "degreesOfFreedomXMLList", "10 INF 12")
        yield kind + "-mixed", doc
    doc = table(kind="expanded")
    doc.find(".//" + SI + "coverageFactorXMLList").text = "2 3 4"
    doc.find(".//" + SI + "coverageProbabilityXMLList").text = "0.95 NaN 0.98"
    yield "mixed-factors", doc
    # Exercise optional columns as the only source of per-row values.
    for field, values in (("distrParameter1", "0.01 0.020 0.03"), ("distrParameter2", "0.1 0.2 0.3"),
                          ("degreesOfFreedom", "10 NaN INF")):
        doc = table(kind="standard")
        parent = doc.find(".//" + SI + "standardMUXMLList")
        si(parent, field + "XMLList", values)
        yield "per-row-" + field, doc
    for field in ("intervalMin", "intervalMax"):
        doc = table(kind="interval", values="1 1 1", magnitudes="0.1 0.1 0.1")
        doc.find(".//" + SI + "intervalMinXMLList").text = "0.9 0.8 0.7"
        doc.find(".//" + SI + "intervalMaxXMLList").text = "1.1 1.2 1.3"
        node = doc.find(".//" + SI + field + "XMLList")
        node.text = node.text.split()[0]
        yield "shared-" + field, doc


def invalid_lengths():
    for kind, field in (("legacy", "uncertainty"), ("legacy-interval", "standardUnc"), ("expanded", "valueExpandedMU")):
        doc = table(kind=kind)
        doc.find(".//" + SI + field + "XMLList").text = "0.1 0.2"
        yield "bad-" + field, doc
    for field in ("valueStandardMU", "distribution", "degreesOfFreedom", "distrParameter1",
                  "distrParameter2", "coverageProbability", "intervalMin", "intervalMax", "coverageFactor"):
        doc = table(kind="expanded" if field == "coverageFactor" else "interval")
        parent = doc.find(".//" + SI + "distributionXMLList").getparent()
        tag = field + "XMLList"
        node = parent.find(SI + tag)
        if node is None:
            node = si(parent, tag, "")
        node.text = {"coverageProbability": "0.9 0.8", "distribution": "normal normal"}.get(field, "2 3")
        yield "bad-" + field, doc


def projection(doc):
    # Compare the complete SI subtree, with shared columns expanded independently.
    def visit(node, size=1):
        if node.tag == SI + "realListXMLList":
            size = len(node.findtext(SI + "valueXMLList").split())
        value = node.text if not len(node) else None
        if value is not None and node.tag.endswith("XMLList"):
            values = value.split()
            value = values * size if len(values) == 1 else values
        return [node.tag, dict(node.attrib), value, [visit(child, size) for child in node]]

    return [visit(node) for node in doc.iter() if node.tag in (SI + "real", SI + "realListXMLList")]


def exercise(run, check, xsd, export):
    models = (NET, LIBRARY)
    docs = dict(fixtures())
    invalid = dict(invalid_lengths())
    inputs = {k: ET.tostring(v, encoding="unicode") for k, v in (docs | invalid).items()}
    reference = {k: projection(v) for k, v in docs.items()}
    for key, doc in (docs | invalid).items():
        check("uncertainty/xsd/" + key, xsd.validate_tree(doc).is_valid, key)

    def verify(path, result, key):
        xml = result.get("xml")
        if not xml:
            check(path, False, result.get("error", result))
            return
        tree = ET.fromstring(xml.encode())
        check(path + "/xsd", xsd.validate_tree(tree).is_valid, key)
        actual = projection(tree)
        check(path + "/fields", actual == reference[key], actual)

    canonical = {}
    wires = {}
    browser = {}
    for writer in models:
        prefix = "uncertainty/" + writer + "/"
        native = run(writer, inputs, "--schematron")
        encoded = run(writer, inputs, "--mcbor-dcc-encode")
        xml = run(writer, inputs)
        wires[writer] = {}
        for key in inputs:
            name = prefix + key
            check(name + "/profile", native[key].get("isValid") == (key in docs), native[key])
            if key in invalid:
                expected = "MU-COUNT" if key in ("bad-valueStandardMU", "bad-valueExpandedMU", "bad-uncertainty",
                                                  "bad-standardUnc") else "MU-PARAMETERS"
                check(name + "/rule", any(f["id"] == expected for f in native[key].get("findings", [])), native[key])
                error_type = "System.FormatException:" if writer == NET else "DSIError:"
                rejected = (not xml[key].get("xml") and not encoded[key].get("hex") and
                            all(row.get("error", "").startswith(error_type) for row in (xml[key], encoded[key])))
                check(name + "/reject", rejected, "Expected a model parse error for invalid column length")
                continue
            verify(name + "/xml", xml[key], key)
            verify(name + "/canonical", encoded[key], key)
            wire = encoded[key].get("hex")
            check(name + "/encode", bool(wire), encoded[key].get("error"))
            if wire:
                wires[writer][key] = wire
        # Sign both the source and the actual model output. A valid signature alone
        # would not detect a field dropped before signing.
        signing = {}
        for key in docs:
            signing["raw:p256#source/" + key] = inputs[key]
            if xml[key].get("xml"):
                signing["raw:p256#model/" + key] = xml[key]["xml"]
            if writer == models[0]:
                canonical[key] = encoded[key].get("xml")
        requests = {}
        for label, signed in run(writer, signing, "--sign").items():
            mode, key = label.split("#")[1].split("/")
            path = prefix + key + "/signed/" + mode
            verify(path, signed, key)
            if signed.get("xml") and signed.get("keys"):
                requests[path] = json.dumps(dict(xml=signed["xml"], profile="p256",
                                                 keys=signed["keys"], policy=ALL, embedded=False))
            else:
                check(path + "/sign", False, signed.get("error"))
        peer = models[1] if writer == models[0] else models[0]
        for path, result in run(peer, requests, "--verify").items():
            check(path + "/" + peer, result.get("valid") is True, result)

        for reader in models:
            decoded = run(reader, wires[writer], "--mcbor-dcc-decode")
            for key, row in decoded.items():
                path = f"uncertainty/{writer}->{reader}/{key}"
                verify(path, row, key)
                check(path + "/bytes", row.get("hex") == wires[writer][key], "Changed on re-encoding")

    for key, xml in inputs.items():
        wire = wires[models[0]].get(key)
        if key in docs:
            check("uncertainty/wire/" + key, bool(wire) and wire == wires[models[1]].get(key),
                  "Different mCBOR-DCC bytes")
        browser[key] = dict(xml=xml, canonical=canonical.get(key), hex=wire, valid=key in docs)
    for writer in models:
        check("uncertainty/" + writer + "/distinct-legacy-lists",
              wires[writer].get("legacy-list") != wires[writer].get("legacy-interval-list"),
              "Expanded uncertainty and coverage interval collapsed to the same bytes")
    if export:
        Path("results/uncertainty.json").write_text(json.dumps(browser, indent=2), encoding="utf8")
    return len(inputs)
