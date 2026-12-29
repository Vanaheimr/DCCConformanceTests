"""Seeded DCC 3.4.0-rc.4 model comparisons and bounded counterexample reduction."""
from copy import deepcopy
import json
from pathlib import Path
from random import Random

from lxml import etree as ET

from signatures import LIBRARY, NET
from uncertainty_suite import projection
from vectors import DCC, SI
from vectors.schematron import find, scalar, si, table


FAMILIES = ("scalar", "expanded-scalar", "legacy-scalar", "plain-list", "standard",
            "expanded", "interval", "legacy", "legacy-interval", "invalid")
DEFAULT_SEED = 340
MODELS = (NET, LIBRARY)


def xml(doc):
    return ET.tostring(doc, encoding="unicode")


def generate(seed, index):
    # Independent streams keep earlier cases stable when increasing the sample size.
    rng = Random(f"dcc-rc4/v1/{seed}/{index}")
    family = FAMILIES[index % len(FAMILIES)]
    unit = rng.choice((r"\volt", r"\ampere", r"\watt", r"\metre"))
    size = rng.randint(2, 9)
    scale = rng.randint(1, 6)

    def number():
        return f"{rng.randint(-1000, 1000)}.{rng.randrange(10 ** scale):0{scale}d}0"

    def column(values):
        return " ".join(rng.choice(values) for _ in range(rng.choice((1, size))))

    if family.endswith("scalar") or family == "invalid":
        kind = {"expanded-scalar": "expanded", "legacy-scalar": "legacy"}.get(family)
        doc = scalar(number(), unit, kind)
        if kind:
            choice = doc.find(".//" + SI + ("expandedUnc" if kind == "legacy" else "expandedMU"))
            si(choice, "distribution", rng.choice(("normal", "rectangular")))
    else:
        kind = None if family == "plain-list" else family
        values = [number() for _ in range(size)]
        if "interval" in family:
            values = [str(rng.randint(-100, 100)) for _ in range(size)]
        doc = table(unit, " ".join(values), kind, column(("0.1", "0.020", "0.3000")))
        if kind:
            parent = doc.find(".//" + SI + "distributionXMLList").getparent()

            def set_column(key, text):
                parent.find(SI + key + "XMLList").text = text

            set_column("distribution", column(("normal", "rectangular", "triangular")))
            if "interval" in family:
                set_column("intervalMin", " ".join(str(int(v) - 1) for v in values))
                set_column("intervalMax", " ".join(str(int(v) + 1) for v in values))
            elif family != "standard":
                set_column("coverageFactor", column(("1", "2.0", "3")))
            if family != "standard":
                set_column("coverageProbability", column(("0.9", "0.95", "NaN")))
            if not family.startswith("legacy"):
                si(parent, "distrParameter1XMLList", column(("0.010", "0.03")))
                if rng.choice((True, False)):
                    si(parent, "distrParameter2XMLList", column(("0.4", "0.600")))
                si(parent, "degreesOfFreedomXMLList", column(("8", "17", "INF", "NaN")))

    find(doc, "uniqueIdentifier").text = f"DCC-{seed}-{index}"
    find(doc, "reportTitle")[0].text = rng.choice(("µV & Ω", "Druck < 10 Pa", "Prüfung Δ", "校准证书"))
    if family == "invalid":
        mutation = index // len(FAMILIES) % 3
        if mutation == 0:
            find(doc, "beginPerformanceDate").text = "2024-02-31"
        elif mutation == 1:
            doc.find(".//" + SI + "value").text = "1,23"
        else:
            del doc.attrib["schemaVersion"]
    return doc


def smaller(doc):
    """Shorten columns together, remove subtrees and simplify individual tokens."""
    values = doc.find(".//" + SI + "valueXMLList")
    if values is not None:
        count = len(values.text.split())
        for size in dict.fromkeys((1, 2, count // 2, count - 1)):
            if not 0 < size < count:
                continue
            candidate = deepcopy(doc)
            for leaf in candidate.iter():
                if leaf.text and not len(leaf) and leaf.tag.endswith("XMLList") and len(leaf.text.split()) == count:
                    leaf.text = " ".join(leaf.text.split()[:size])
            yield candidate
    for node in doc.iterdescendants():
        # A fresh copy isolates each candidate. The XSD oracle filters mandatory nodes.
        candidate = deepcopy(doc)
        path = node.getroottree().getelementpath(node)
        target = candidate.find(path)
        target.getparent().remove(target)
        yield candidate

    for node in doc.iterdescendants():
        if len(node) or not node.text or len(node.text) < 2:
            continue
        candidate = deepcopy(doc)
        target = candidate.find(node.getroottree().getelementpath(node))
        target.text = node.text.split()[0] if " " in node.text.strip() else "1"
        yield candidate


def minimize(doc, preserves, limit=40, eligible=lambda doc: True):
    """Greedy reduction. Bound expensive adapter calls, including a failed last pass."""
    current = doc
    seen = {xml(current)}
    attempts = 0
    while attempts < limit:
        current_size = len(xml(current).encode())
        for candidate in smaller(current):
            text = xml(candidate)
            if text in seen or len(text.encode()) >= current_size:
                continue
            seen.add(text)
            if not eligible(candidate):
                continue
            attempts += 1
            if preserves(candidate):
                current = candidate
                break
            if attempts == limit:
                return current, attempts
        else:
            break
    return current, attempts


def fields(doc):
    return (doc.findtext(".//" + DCC + "uniqueIdentifier"),
            [n.text for n in doc.findall(".//" + DCC + "reportTitle/" + DCC + "content")],
            projection(doc))


def compare(run, xsd, docs, valid, only=None):
    """Return independently checkable properties for every ID, plus the reference wire."""
    source = {key: xml(doc) for key, doc in docs.items()}
    positive = {k: v for k, v in source.items() if valid[k]}
    expected = {key: fields(docs[key]) for key in positive}
    outcomes = {k: {"xsd": xsd.validate_tree(doc).is_valid == valid[k]} for k, doc in docs.items()}

    def inspect(key, path, result):
        out = result.get("xml")
        if not out:
            outcomes[key][path + "/parse"] = False
            return
        try:
            tree = ET.fromstring(out.encode())
        except ET.XMLSyntaxError:
            outcomes[key][path + "/well-formed"] = False
            return
        schema_valid = xsd.validate_tree(tree).is_valid
        outcomes[key][path + "/xsd"] = schema_valid
        if schema_valid:
            outcomes[key][path + "/fields"] = fields(tree) == expected[key]

    # A reducer trial only needs the original failing adapter path.
    encodings = {}
    for writer in MODELS:
        if only and only != "writer-bytes" and not only.startswith(writer):
            continue
        if not only or only == writer + "/validation":
            validated = run(writer, source, "--validate")
            for key in docs:
                outcomes[key][writer + "/validation"] = validated[key].get("valid") is valid[key]
        if not only or only.startswith(writer + "/xml/"):
            for key, result in run(writer, positive).items():
                inspect(key, writer + "/xml", result)
        if only and only != "writer-bytes" and not only.startswith((writer + "->", writer + "/canonical/")):
            continue
        encoded = run(writer, positive, "--mcbor-dcc-encode")
        encodings[writer] = encoded
        for key, result in encoded.items():
            inspect(key, writer + "/canonical", result)
        wires = {key: row["hex"] for key, row in encoded.items() if row.get("hex")}
        for reader in MODELS:
            if only and not only.startswith(writer + "->" + reader + "/"):
                continue
            for key, row in run(reader, wires, "--mcbor-dcc-decode").items():
                path = writer + "->" + reader
                inspect(key, path, row)
                outcomes[key][path + "/bytes"] = row.get("hex") == wires[key]
    if not only or only == "writer-bytes":
        for key in positive:
            ref = encodings[NET][key].get("hex")
            outcomes[key]["writer-bytes"] = bool(ref) and ref == encodings[LIBRARY][key].get("hex")
    return outcomes, encodings.get(NET, {})


def exercise(run, check, xsd, extended, export, seed, case=None, results=Path("results")):
    count = 100 if extended else 20
    if case is not None:
        if not case.isdigit() or not 0 <= int(case) < 100:
            raise ValueError("Generated --case must be an index from 0 to 99")
        indices = [int(case)]
    else:
        indices = range(count)
    docs = {str(i): generate(seed, i) for i in indices}
    families = {k: FAMILIES[int(k) % len(FAMILIES)] for k in docs}
    valid = {k: family != "invalid" for k, family in families.items()}
    outcomes, encoded = compare(run, xsd, docs, valid)
    summary = dict(seed=seed, cases=len(docs), checks=sum(map(len, outcomes.values())), reductions=[])
    browser = {}
    for key, doc in docs.items():
        name = f"generated/{seed}/{key}/"
        for path, ok in outcomes[key].items():
            check(name + path, ok, f"Replay with --suite generated --seed {seed} --case {key}")
        row = encoded.get(key, {})
        browser[key] = dict(family=families[key], xml=xml(doc), valid=valid[key],
                            canonical=row.get("xml"), hex=row.get("hex"))
        failure = next((p for p, ok in outcomes[key].items() if not ok), None)
        if failure is None or len(summary["reductions"]) >= 2:
            continue

        def reproduces(candidate):
            verdict, _ = compare(run, xsd, {key: candidate}, valid, only=failure)
            return verdict[key].get(failure) is False

        prefix = results / f"generated-{seed}-{key}"
        prefix.with_suffix(".xml").write_text(xml(doc), encoding="utf8")
        original_valid = xsd.validate_tree(doc).is_valid
        minimal, attempts = minimize(doc, reproduces, eligible=lambda d: xsd.validate_tree(d).is_valid == original_valid)
        prefix.with_suffix(".min.xml").write_text(xml(minimal), encoding="utf8")
        summary["reductions"].append(dict(case=key, property=failure, attempts=attempts,
                                          originalBytes=len(xml(doc).encode()), reducedBytes=len(xml(minimal).encode())))
    if export:
        (results / "generated.json").write_text(json.dumps(dict(seed=seed, cases=browser)), encoding="utf8")
    return summary
