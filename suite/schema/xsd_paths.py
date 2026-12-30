"""Reachable XML paths of the pinned DCC, D-SI and XMLDSig schemas."""
from collections import defaultdict
from functools import cache

from lxml import etree as ET

from suite.crypto.signatures import DS
from vectors import DCC, SI

XS = "{http://www.w3.org/2001/XMLSchema}"
PREFIX = {uri[1:-1]: prefix for uri, prefix in ((XS, "xs"), (DCC, "dcc"), (SI, "si"), (DS, "ds"))}
ROOT = "dcc:digitalCalibrationCertificate"


def name(tag):
    q = ET.QName(tag)
    if not q.namespace:
        return q.localname
    return PREFIX[q.namespace] + ":" + q.localname if q.namespace in PREFIX else tag


def ref(node, key):
    prefix, _, local = node.get(key).rpartition(":")
    return PREFIX[node.nsmap[prefix or None]] + ":" + local


class Schema:
    """A state is a complex type. Each edge consumes one element or attribute.

    Keep recursive references and shared types instead of materializing the
    Cartesian product of all contexts. None denotes a terminal edge.
    """

    def __init__(self, ptb, folder):
        self.nodes = {}
        self.types = {}
        self.fields = {}
        self.declarations = {}
        self.members = defaultdict(list)
        for file in (ptb, folder / "SI_Format.xsd", folder / "xmldsig-core-schema.xsd"):
            root = ET.parse(str(file), ET.XMLParser(no_network=True, resolve_entities=False)).getroot()
            prefix = PREFIX[root.get("targetNamespace")]
            assert root.get("elementFormDefault") == "qualified"
            assert root.get("attributeFormDefault", "unqualified") == "unqualified"
            for node in root:
                if node.get("name"):
                    key = prefix + ":" + node.get("name")
                    self.declarations[node.tag, key] = node
                    if node.get("substitutionGroup"):
                        self.members[ref(node, "substitutionGroup")].append(node)
        self.nodes["/"] = {ROOT: self.target(self.declarations[XS + "element", ROOT])}

    @staticmethod
    def qualified(node):
        return PREFIX[node.getroottree().getroot().get("targetNamespace")] + ":" + node.get("name")

    def target(self, node):
        if node.get("type"):
            key = ref(node, "type")
            typ = self.declarations.get((XS + "complexType", key))
            if typ is None and not key.startswith("xs:") and (XS + "simpleType", key) not in self.declarations:
                raise ValueError(f"Unresolved type {key}")
        else:
            typ = node.find(XS + "complexType")
            key = self.qualified(node) + "#" + str(node.sourceline)
        if typ is None:
            return None
        if key not in self.nodes:
            self.nodes[key] = {}
            self.types[key] = typ
            self.fields[key] = {}
            self.expand(typ, key)
        return key

    def expand(self, parent, state):
        edges = self.nodes[state]
        for node in parent:
            if not isinstance(node.tag, str) or node.tag == XS + "annotation":
                continue
            kind = ET.QName(node).localname
            if kind in ("group", "attributeGroup"):
                self.expand(self.declarations[node.tag, ref(node, "ref")], state)
            elif kind in ("sequence", "all", "choice", "simpleContent", "complexContent", "extension"):
                if kind == "extension" and (XS + "complexType", ref(node, "base")) in self.declarations:
                    self.expand(self.declarations[XS + "complexType", ref(node, "base")], state)
                self.expand(node, state)
            elif kind == "attribute":
                edges["@" + node.get("name")] = None
                self.fields[state]["@" + node.get("name")] = node
            elif kind == "any":
                edges["*"] = None
            elif kind == "element":
                element = self.declarations[node.tag, ref(node, "ref")] if node.get("ref") else node
                for item in [element, *self.members.get(self.qualified(element), ())]:
                    if item.get("abstract") != "true":
                        step = self.qualified(item)
                        self.fields[state][step] = item
                        target = self.target(item)
                        if edges.setdefault(step, target) != target:
                            raise ValueError(f"Ambiguous type for {step}")
            else:
                raise ValueError(f"Unhandled XSD construct {kind}")

    def path_count(self):
        """Count paths up to and including the first back edge on each branch."""
        @cache
        def count(state, stack):
            if not state or state in stack:
                return 0
            edges = self.nodes[state]
            return len(edges) + sum(count(child, stack | {state}) for child in edges.values())
        return count("/", frozenset())

    def trace(self, root):
        """Map actual instances, including recursive descendants, to schema edges."""
        def step(state, key, path, node):
            edges = self.nodes[state]
            if key not in edges and "*" in edges and not key.startswith("@"):
                key = "*"
            path += "/" + key
            if key not in edges:
                raise ValueError(f"Unmapped XSD path {path} in {state}")
            yield path, state, key
            target = edges[key]
            if not target:
                return
            for attr in node.attrib:
                if attr != HINT:
                    yield from step(target, "@" + name(attr), path, node)
            for child in node:
                if isinstance(child.tag, str):
                    yield from step(target, name(child.tag), path, child)

        yield from step("/", name(root.tag), "", root)



HINT = "{http://www.w3.org/2001/XMLSchema-instance}schemaLocation"
COLUMNS = {SI + field + "XMLList" for field in (
    "uncertainty", "standardUnc", "valueStandardMU", "valueExpandedMU", "coverageFactor",
    "coverageProbability", "intervalMin", "intervalMax", "distribution", "degreesOfFreedom",
    "distrParameter1", "distrParameter2")}


def snapshot(root):
    """Independent, occurrence-sensitive XML comparison, including wildcard contents."""
    fields = {}

    def visit(node, path, rows):
        if node.tag == SI + "realListXMLList":
            rows = len(node.findtext(SI + "valueXMLList", "").split())
        for key, value in node.items():
            if key != HINT:
                fields[path + "/@" + name(key)] = value
        children = [c for c in node if isinstance(c.tag, str)]
        if node.tag == DCC + "administrativeData":  # xs:all
            children.sort(key=lambda c: c.tag)
        if children:
            fields[path] = [name(c.tag) for c in children]
            if (node.text or "").strip():
                fields[path + "/text()"] = node.text
        elif rows and node.tag in COLUMNS:
            values = (node.text or "").split()
            fields[path] = values * rows if len(values) == 1 else values
        else:
            fields[path] = node.text
        indices = defaultdict(int)
        for child in children:
            indices[child.tag] += 1
            where = f"{path}/{name(child.tag)}[{indices[child.tag]}]"
            visit(child, where, rows)
            if (child.tail or "").strip():
                fields[where + "/tail()"] = child.tail

    visit(root, "/" + name(root.tag), 0)
    return fields


def differences(before, after):
    for path in sorted(before.keys() | after.keys()):
        if path not in after:
            yield dict(path=path, change="missing", expected=before[path])
        elif path not in before:
            yield dict(path=path, change="added", actual=after[path])
        elif before[path] != after[path]:
            yield dict(path=path, change="changed", expected=before[path], actual=after[path])


def paths(nodes, state="/", prefix="", stack=frozenset()):
    """Stream simple paths, retaining the target of every back edge."""
    for edge, target in nodes[state].items():
        path = prefix + "/" + edge
        yield path, target, target in stack
        if target and target not in stack:
            yield from paths(nodes, target, path, stack | {target})


def observed_paths(report):
    """Include actual paths even when an instance goes beyond a recursive edge."""
    for path in report["paths"]:
        target = "/"
        stack = set()
        for edge in path[1:].split("/"):
            stack.add(target)
            target = report["schema"][target][edge]
        yield path, target, target in stack


def coverage(report, cases, channel):
    if not cases:
        return ""
    tested = [report["cases"][key][channel] for key in cases if channel in report["cases"][key]]
    return f"{sum(tested)}/{len(tested)}" if tested else ""


if __name__ == "__main__":
    import argparse
    import csv
    import json
    import sys
    from pathlib import Path

    parser = argparse.ArgumentParser(description="Expand an XSD coverage report as CSV on stdout")
    parser.add_argument("--report", type=Path, default=Path("results/xsd-paths.json"))
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--observed", action="store_true", help="Only actual paths, including recursive instances")
    mode.add_argument("--missing", action="store_true", help="Only paths without a source document")
    parser.add_argument("--contains", default="", help="Only paths containing this literal substring")
    args = parser.parse_args()
    report = json.loads(args.report.read_bytes())
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["path", "target", "recursive", "sources", *report["channels"]])
    empty = [""] * len(report["channels"])
    inventory = observed_paths(report) if args.observed else paths(report["schema"])
    for path, target, recursive in inventory:
        cases = report["paths"].get(path, [])
        if (cases and args.missing) or args.contains not in path:
            continue
        scores = [coverage(report, cases, channel) for channel in report["channels"]] if cases else empty
        writer.writerow([path, target, recursive, len(cases), *scores])
