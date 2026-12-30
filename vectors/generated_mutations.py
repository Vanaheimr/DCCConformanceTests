"""One XSD edit per copy of an otherwise valid generated measurement tree."""
from collections import defaultdict
from copy import deepcopy
from dataclasses import dataclass
from random import Random

from lxml import etree as ET

from vectors import DCC
from vectors.xsd_constraints import BOUNDARIES, BUILTINS, clone
from suite.schema.xsd_paths import ROOT, XS, name, ref


@dataclass(frozen=True)
class Mutation:
    operator: str
    path: str
    state: str
    valid: bool
    doc: ET._Element


def candidates(schema, doc):
    """Use actual occurrence declarations. Never infer expectations from a validation run."""
    options = defaultdict(list)

    def visit(parent, state, inside):
        if inside and "id" in parent.attrib:
            decl = schema.fields[state]["@id"]
            if decl.get("type") and ref(decl, "type") == "xs:ID":
                for op in ("valid-id", "invalid-id"):
                    options[op].append((parent, state, BUILTINS["xs:ID"]))
        for node in parent:
            key = name(node.tag)
            decl = schema.fields[state][key]
            child = schema.nodes[state][key]
            if child:
                visit(node, child, inside or node.tag == DCC + "data")
            if not inside:
                continue
            if not child and decl.get("type"):
                typ = ref(decl, "type")
                bounds = BOUNDARIES.get(typ) or BUILTINS.get(typ)
                if bounds and bounds[1] and any(v != node.text for v in bounds[0]):
                    for op in ("in-range", "out-of-range"):
                        options[op].append((node, state, bounds))

                simple = schema.declarations.get((XS + "simpleType", typ))
                item = simple.find(XS + "list") if simple is not None else None
                if item is not None and node.text and len(node.text.split()) >= 2:
                    kind = ref(item, "itemType")
                    limits = BOUNDARIES.get(kind) or BUILTINS.get(kind)
                    if limits:
                        # Keep the item count fixed. Whitespace is an XSD list separator.
                        tokens = tuple([v for v in group if v and len(v.split()) == 1] for group in limits)
                        if len(tokens[0]) > 1 and tokens[1]:
                            for op in ("valid-item", "invalid-item"):
                                options[op].append((node, state, tokens))

            # A global declaration does not carry the cardinality of a local ref.
            # Only use direct particles of a non-repeating, mandatory sequence.
            seq = decl.getparent()
            if (seq.tag != XS + "sequence" or seq.getparent() is not schema.types[state]
                    or seq.get("minOccurs", "1") != "1" or seq.get("maxOccurs", "1") != "1"):
                continue
            item = (node, state, None)
            if decl.get("maxOccurs", "1") == "1":
                options["duplicate-singleton"].append(item)
                if decl.get("minOccurs", "1") == "0":
                    options["omit-optional"].append(item)
                else:
                    options["omit-required"].append(item)
            elif decl.get("maxOccurs") == "unbounded" and not any(n.get("id") for n in node.iter()):
                options["repeat"].append(item)
            following = node.getnext()
            if following is not None and following.tag != node.tag:
                other = schema.fields[state][name(following.tag)]
                if other.getparent() is seq:
                    options["reverse-order"].append(item)

    visit(doc, schema.nodes["/"][ROOT], False)
    return options


def mutations(schema, doc, seed, index):
    rng = Random(f"dcc-rc4/edits/v1/{seed}/{index}")
    choices = candidates(schema, doc)
    for valid, operators in (
        (True, ("in-range", "omit-optional", "repeat", "valid-id", "valid-item")),
        (False, ("out-of-range", "omit-required", "duplicate-singleton", "reverse-order", "invalid-id", "invalid-item")),
    ):
        available = [op for op in operators if choices[op]]
        op = available[(index // 10 + index % 10) % len(available)]
        node, state, bounds = rng.choice(choices[op])
        root, target = clone(node)
        path = doc.getroottree().getpath(node)
        if bounds:
            values = bounds[0 if valid else 1]
            if op.endswith("-id"):
                path += "/@id"
                target.set("id", rng.choice(values))
            elif op.endswith("-item"):
                items = target.text.split()
                pos = rng.randrange(len(items))
                items[pos] = rng.choice([v for v in values if v != items[pos]])
                target.text = " ".join(items)
            else:
                target.text = rng.choice([v for v in values if v != node.text])
        elif op.startswith("omit-"):
            target.getparent().remove(target)
        elif op == "reverse-order":
            target.addprevious(target.getnext())
        else:
            target.addnext(deepcopy(target))
        yield Mutation(op, path, state, valid, root)
