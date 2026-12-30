"""Exercise XSD compositors in complete certificates using valid child subtrees."""
from copy import deepcopy
from itertools import combinations, product

from vectors.xsd_constraints import case, clone
from suite.schema.xsd_paths import XS, ref

PARTICLES = {XS + kind for kind in ("element", "any", "group", "sequence", "all", "choice")}


def parts(node):
    return [child for child in node if child.tag in PARTICLES]


def repeatable(node):
    return node.get("maxOccurs") == "unbounded"


def optional(node):
    if node.get("minOccurs") == "0":
        return True
    if node.tag == XS + "choice":
        return any(map(optional, parts(node)))
    if node.tag in (XS + "sequence", XS + "all"):
        return all(map(optional, parts(node)))
    return False


class Content:
    """Build one layer at a time. Nested types keep their own valid examples."""

    def __init__(self, examples, state):
        self.examples = examples
        self.schema = examples.schema
        self.state = state
        self.host = examples.parents[state]

    def names(self, particle):
        if particle.tag == XS + "any":
            return ["*"]
        if particle.get("ref"):
            key = ref(particle, "ref")
            if self.schema.members.get(key):
                return [self.schema.qualified(item) for item in self.schema.members[key]]
            return [key]
        return [self.schema.qualified(particle)]

    def children(self, node):
        if node.tag == XS + "group":
            group = self.schema.declarations[XS + "group", ref(node, "ref")]
            return parts(group)
        return parts(node)

    def render(self, node, edits):
        if node in edits:
            return edits[node]
        if node.tag in (XS + "element", XS + "any"):
            return [self.examples.children[self.state, self.names(node)[0]]]
        children = self.children(node)
        if node.tag == XS + "choice":
            children = children[:1]
        return [item for child in children for item in self.render(child, edits)]

    def build(self, label, expected, edits):
        root, parent = clone(self.host)
        parent[:] = [deepcopy(child) for child in self.render(self.schema.types[self.state], edits)]
        # Combining independent examples may duplicate IDs or detach IDREFs.
        # All of these attributes are optional. Exercise their lexical rules separately.
        for node in root.iter():
            for attr in ("id", "Id", "refId"):
                node.attrib.pop(attr, None)
        return case(label, expected, root)

    def choice(self, node, label):
        arms = parts(node)
        options = [self.render(arm, {}) for arm in arms]
        # X509Data has a singleton choice inside a repeating sequence.
        multiple = repeatable(node) or repeatable(node.getparent())
        yield self.build(label + "/empty", optional(node), {node: []})
        for i, option in enumerate(options):
            yield self.build(f"{label}/branch-{i}", True, {node: option})
            yield self.build(f"{label}/twice-{i}", multiple or repeatable(arms[i]), {node: option * 2})
        for i, j in combinations(range(len(options)), 2):
            yield self.build(f"{label}/pair-{i}-{j}", multiple, {node: options[i] + options[j]})
            if multiple:
                yield self.build(f"{label}/pair-{j}-{i}", True, {node: options[j] + options[i]})

    def siblings(self, left, right, label):
        def variants(node):
            options = []
            for arm in parts(node):
                if arm.tag == XS + "group":
                    nested, = self.children(arm)
                    options.extend(self.render(option, {}) for option in parts(nested))
                else:
                    options.append(self.render(arm, {}))
            if optional(node):
                options.append([])
            return enumerate(options)

        for (i, a), (j, b) in product(variants(left), variants(right)):
            yield self.build(f"{label}/{i}-{j}", True, {left: a, right: b})

    def ordered(self, node, label):
        fields = parts(node)
        rows = [self.render(field, {}) for field in fields]
        yield self.build(label + "/full", True, {})
        for i, field in enumerate(fields):
            if field.tag not in (XS + "element", XS + "any"):
                continue
            path = f"{label}/field-{i}"
            yield self.build(path + "/zero", optional(field), {field: []})
            yield self.build(path + "/two", repeatable(field), {field: rows[i] * 2})
            names = self.names(field)
            if len(names) > 1:
                values = [self.examples.children[self.state, key] for key in names]
                for j, alternative in enumerate(values[1:], 1):
                    yield self.build(f"{path}/substitute-{j}", True, {field: [alternative]})
                yield self.build(path + "/mixed", repeatable(field), {field: values})

        unordered = node.tag == XS + "all"
        swaps = combinations(range(len(fields)), 2) if unordered else zip(range(len(fields)), range(1, len(fields)))
        for i, j in swaps:
            yield self.build(f"{label}/swap-{i}-{j}", unordered, {fields[i]: rows[j], fields[j]: rows[i]})
        if unordered:
            reverse = [child for row in reversed(rows) for child in row]
            yield self.build(label + "/reverse", True, {node: reverse})
            extra = [field for field in fields if optional(field)]
            for flags in product((0, 1), repeat=len(extra)):
                yield self.build(label + "/optional-" + "".join(map(str, flags)), True,
                                 {p: [] for p, keep in zip(extra, flags) if not keep})

    def cases(self):
        for node in parts(self.schema.types[self.state]):
            if node.tag in (XS + "sequence", XS + "all") and not repeatable(node):
                yield from self.ordered(node, ("all/" if node.tag == XS + "all" else "sequence/") + self.state)
            choices = [node] if node.tag == XS + "choice" else [p for p in parts(node) if p.tag == XS + "choice"]
            for i, choice in enumerate(choices):
                yield from self.choice(choice, f"choice/{self.state}/{i}")
            for (i, left), (j, right) in combinations(enumerate(choices), 2):
                yield from self.siblings(left, right, f"siblings/{self.state}/{i}-{j}")

            # A sequence can repeat independently of the multiplicities of
            # its children (rich text, X.509 data, SPKI and Object).
            for i, sequence in enumerate([node, *parts(node)]):
                if sequence.tag == XS + "sequence" and repeatable(sequence):
                    label = f"repeat/{self.state}/{i}"
                    row = self.render(sequence, {})
                    yield self.build(label + "/empty", optional(sequence), {sequence: []})
                    yield self.build(label + "/twice", True, {sequence: row * 2})


def structures(samples):
    for state in sorted(samples.parents):
        yield from Content(samples, state).cases()
    # The named primitive group contributes one more choice, inside the
    # quantity type's first choice. Select that arm explicitly.
    group = samples.schema.declarations[XS + "group", "dcc:primitiveQuantityGroup"]
    yield from Content(samples, "dcc:quantityType").choice(parts(group)[0], "choice/dcc:primitiveQuantityGroup/0")
