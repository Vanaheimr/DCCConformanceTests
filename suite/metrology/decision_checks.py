"""ILAC-G8 decisions, DCC statement mutations and XML/mCBOR-DCC interchange."""
import json
from decimal import Decimal
from itertools import chain
from pathlib import Path

from lxml import etree as ET

from vectors import DCC, SI
from vectors.decisions import vectors
from vectors.joint_conformity import vectors as joint_vectors


def inspect(xml, request, expected, xsd):
    doc = ET.fromstring(xml.encode())
    if not xsd.validate_tree(doc).is_valid:
        return False
    source = ET.fromstring(request["xml"].encode())

    # Compare the complete draft after removing only the newly issued statements.
    from suite.cli import content
    statements = list(doc.iter(DCC + "statement"))
    container = doc.find(DCC + "administrativeData/" + DCC + "statements")
    if container is None:
        return False
    container.getparent().remove(container)
    for root in (source, doc):
        for node in root.iter():
            if node.tag.startswith(SI) and node.tag != SI + "unit" and not len(node):
                # Leading zeros and the sign of zero can change. Preserve decimal scale.
                value = Decimal(node.text)
                node.text = format(value if value else value.copy_abs(), "f")
    if content(source) != content(doc):
        return False
    ids = [q.get("id") for q in source.iter(DCC + "quantity")]
    if "joint" in request:
        if len(statements) != 1 + len(ids):
            return False
        for axis, key, status in zip(statements[1:], ids, expected["individual"], strict=True):
            if axis.get("refId") != key or axis.findtext(DCC + "conformity") != status:
                return False
    elif len(statements) != 1:
        return False
    statement = statements[0]
    tag = "conformity" if len(ids) == 1 or "joint" in request else "conformityXMLList"
    return (statement.get("refId") == " ".join(ids) and
            statement.findtext(DCC + "convention") == expected["convention"] and
            statement.findtext(DCC + tag) == " ".join(expected["statuses"]))


def exercise(run, check, xsd, extended, export):
    inputs, expected, browser, previous = {}, {}, {}, {}
    for key, request, target in chain(vectors(extended), joint_vectors(extended)):
        if key in inputs:
            raise ValueError(f"Duplicate decision case {key}")
        inputs[key], expected[key] = request, target
        if "xml" in request:
            verdict = xsd.validate_tree(ET.fromstring(request["xml"].encode()))
            check(f"decision/input/{key}", verdict.is_valid, verdict.errors)
    requests = {k: json.dumps(v) for k, v in inputs.items()}
    peers = ("DCC.NET", "DCC.TS", "DCC.RS")
    for writer in peers:
        incoming = {}
        replies = run(writer, requests, "--decision")
        for key in requests:
            response = replies.get(key, {})
            path = f"decision/{writer}/{key}"
            target = expected[key]
            if export and writer == "DCC.TS":
                browser[path] = dict(input=requests[key], expected=dict(response))
            xml, binary = response.pop("xml", None), response.pop("hex", None)
            check(path, response == target, (target, response))
            if not inputs[key].get("capture") or target.get("rejected"):
                continue
            check(path + "/export", bool(xml and binary and inspect(xml, inputs[key], target, xsd)), xml)
            if not xml or not binary:
                continue
            if key in previous:
                label = "canonical" if writer == "DCC.TS" else f"canonical/{writer}"
                check(f"decision/{label}/{key}", previous[key] == (xml, binary), "Canonical XML or mCBOR differs")
            else:
                previous[key] = xml, binary
            rule = {k: v for k, v in inputs[key].items() if k not in ("capture", "xml")}
            for wire, payload in (("xml", xml), ("hex", binary)):
                incoming[f"{wire}/{key}"] = json.dumps(rule | {wire: payload})

        for reader in peers:
            if reader == writer:
                continue
            replies = run(reader, incoming, "--decision")
            for name in incoming:
                response = replies.get(name, {})
                _, key = name.split("/")
                path = f"decision/{writer}->{reader}/{name}"
                check(path, response == expected[key], (expected[key], response))
                if export and reader == "DCC.TS":
                    browser[path] = dict(input=incoming[name], expected=expected[key])
                if export and writer == "DCC.TS":
                    browser[f"decision/browser->{reader}/{name}"] = dict(input="", expected=expected[key])

    if export:
        Path("results/decisions.json").write_text(json.dumps(browser, indent=2), encoding="utf8")
        cases = {k: (request, expected[k]) for k, request in inputs.items()}
        Path("results/wasm-decisions.json").write_text(json.dumps(cases), encoding="utf8")
    joint = sum("joint" in r for r in inputs.values())
    return len(requests) - joint, joint, len(requests)
