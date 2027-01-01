"""Seeded DCC 3.4.0-rc.4 model comparisons and bounded counterexample reduction."""
from collections import Counter
from copy import deepcopy
from itertools import combinations
import json
from pathlib import Path
from random import Random

from lxml import etree as ET

from suite import generated_signatures
from suite.crypto.signatures import LIBRARY, NET, RUST
from suite.generated_signatures import MODELS
from suite.schema.uncertainty_suite import projection
from vectors import SI, generated
from vectors.generated_mutations import mutations
from vectors.schematron import find, scalar, si, table
from suite.schema.xsd_paths import snapshot


FAMILIES = ("scalar", "expanded-scalar", "legacy-scalar", "plain-list", "standard",
            "expanded", "interval", "legacy", "legacy-interval", "invalid")
DEFAULT_SEED = 340
# Fixed source identities for signed-zero regressions, independent of the run seed.
ZERO_CASES = {
    (58, 419): ("valuePhaseXMLList", "-0.00"),
    (59, 426): ("value", "-0.000"),
    (64, 772): ("valueImagXMLList", "-0.00"),
}
LIMIT = 1000


def xml(doc):
    return ET.tostring(doc, encoding="unicode")


def generate(seed, index):
    if index >= 100:
        return generated.measurement(seed, index)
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
    for series in doc.iter(SI + "realListXMLList", SI + "complexListXMLList"):
        # Shrink aligned reading columns together, never the independent matrix axes.
        first = next((n for n in series if n.tag.startswith(SI + "value") and n.text), None)
        if first is None:
            continue
        count = len(first.text.split())
        for size in dict.fromkeys((1, 2, count // 2, count - 1)):
            if not 0 < size < count:
                continue
            candidate = deepcopy(doc)
            target = candidate.find(series.getroottree().getelementpath(series))
            for leaf in target.iterdescendants():
                if any("covarianceMatrix" in n.tag for n in leaf.iterancestors()):
                    continue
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
    return snapshot(doc), projection(doc)


def validate(run, xsd, docs, valid, only=None):
    outcomes = {k: {"xsd": xsd.validate_tree(doc).is_valid == valid[k]} for k, doc in docs.items()}
    for writer in MODELS:
        if only and only not in (writer + "/validation", writer + "/stream"):
            continue
        for key, result in run(writer, {k: xml(doc) for k, doc in docs.items()}, "--validate").items():
            outcomes[key][writer + "/validation"] = result.get("valid") is valid[key]
            if writer == NET:
                outcomes[key][writer + "/stream"] = result.get("streamValid") is valid[key]
    return outcomes


def compare(run, xsd, docs, valid, only=None):
    """Return independently checkable properties for every ID, plus the reference wire."""
    # Retain the original .NET/TS property names for saved reducer replays.
    comparisons = {}
    for a, b in combinations(MODELS, 2):
        prefix = "" if (a, b) == (NET, LIBRARY) else f"{a}={b}/"
        for field, name in (("hex", "writer-bytes"), ("xml", "writer-canonical")):
            comparisons[prefix + name] = (a, b, field)
    positive = {k: xml(v) for k, v in docs.items() if valid[k]}
    expected = {key: fields(docs[key]) for key in positive}
    outcomes = validate(run, xsd, docs, valid, only)
    if not positive:
        return outcomes, {}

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

    def read_xml(model, inputs):
        # The Rust runner also exposes a quantities-only mode. Exercise the full model here.
        return run(model, inputs, "--document") if model == RUST else run(model, inputs)

    # A reducer trial only needs the original failing adapter path.
    # Check single writers first so a lossy serialization reduces to the writer
    # itself, without requiring an unrelated reader to reproduce the loss.
    documents = {}
    for writer in MODELS:
        if only and not only.startswith((writer + "/xml/", writer + "/xml->")):
            continue
        serialized = read_xml(writer, positive)
        for key, result in serialized.items():
            inspect(key, writer + "/xml", result)
        documents[writer] = {k: row["xml"] for k, row in serialized.items() if row.get("xml")}
    for writer, inputs in documents.items():
        for reader in MODELS:
            path = writer + "/xml->" + reader
            if not only or only.startswith(path + "/"):
                for key, result in read_xml(reader, inputs).items():
                    inspect(key, path, result)

    encodings = {}
    for writer in MODELS:
        if only in comparisons:
            if writer not in comparisons[only][:2]:
                continue
        elif only and not only.startswith((writer + "->", writer + "/canonical/")):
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
                outcomes[key][path + "/canonical"] = bool(row.get("xml")) and row["xml"] == encoded[key].get("xml")
    for name, (left, right, field) in comparisons.items():
        if only and only != name:
            continue
        for key in positive:
            value = encodings[left][key].get(field)
            outcomes[key][name] = bool(value) and value == encodings[right][key].get(field)
    return outcomes, encodings.get(NET, {})


def indices(extended, case=None):
    if case is not None:
        if not case.isdecimal() or not 0 <= int(case) < LIMIT:
            raise ValueError(f"Generated --case must be an index from 0 to {LIMIT - 1}")
        return [int(case)]
    return range(LIMIT) if extended else [*range(20), *range(100, 180)]


def exercise(run, check, xsd, extended, export, seed, case=None, results=Path("results"), *, schema=None):
    ids = indices(extended, case)
    docs = {str(i): generate(seed, i) for i in ids}
    families = {str(i): (FAMILIES if i < 100 else generated.FAMILIES)[i % 10] for i in ids}
    valid = {k: family != "invalid" for k, family in families.items()}
    regressions = {}
    if case is None:
        for (fixed_seed, index), (field, token) in ZERO_CASES.items():
            source = generate(fixed_seed, index)
            if not any(token in (n.text or "").split() for n in source.iter(SI + field)):
                raise ValueError(f"Lost signed zero in {fixed_seed}/{index}")
            regressions[f"regression/{fixed_seed}/{index}"] = source
    outcomes, encoded = compare(run, xsd, docs | regressions, valid | dict.fromkeys(regressions, True))
    xml_paths = sum(1 for rows in outcomes.values() for prop in rows if "/xml->" in prop and prop.endswith("/fields"))
    binary_paths = sum(1 for rows in outcomes.values() for prop in rows if prop.endswith("/bytes"))
    regression_checks = 0
    for key in regressions:
        for path, ok in outcomes.pop(key).items():
            regression_checks += 1
            check(f"generated/{key}/{path}", ok, f"Signed zero lost in {key}")
    edits = {}
    for i in ids:
        if i >= 100:
            for edit in mutations(schema, docs[str(i)], seed, i):
                edits[f"{i}/mutation/{edit.operator}"] = edit
    if edits:
        outcomes.update(validate(run, xsd, {k: e.doc for k, e in edits.items()},
                                 {k: e.valid for k, e in edits.items()}))
    sample = {str(i): docs[str(i)] for i in ids if generated_signatures.selected(i)}
    errors = {}
    signed = generated_signatures.exercise(run, xsd, sample, encoded, outcomes, errors=errors)
    summary = dict(seed=seed, cases=len(docs), families=dict(Counter(families.values())),
                   mutations=len(edits), operators=dict(Counter(e.operator for e in edits.values())),
                   signedCases=len(sample), assessments=len(signed), models=list(MODELS),
                   xmlRoundTrips=xml_paths, mcborRoundTrips=binary_paths,
                   nativeAssessments=sum(1 for rows in outcomes.values() for prop in rows
                                         if prop.startswith("signed/") and prop.endswith("/integrity")),
                   regressions=len(regressions), checks=sum(map(len, outcomes.values())) + regression_checks, reductions=[])
    for key, checks in outcomes.items():
        index = key.split("/")[0]
        edit = edits.get(key)
        doc = edit.doc if edit else docs[key]
        hint = f"Replay with --suite generated --seed {seed} --case {index}"
        if edit:
            hint += f" ({edit.state} at {edit.path})"
        for path, ok in checks.items():
            reason = errors.get((key, path))
            check(f"generated/{seed}/{key}/{path}", ok, f"{reason}. {hint}" if reason else hint)
        failure = next((p for p, ok in checks.items() if not ok), None)
        if failure is None or len(summary["reductions"]) >= 2:
            continue

        def reproduces(candidate):
            trial = {key: candidate}
            if edit:
                verdict = validate(run, xsd, trial, {key: edit.valid}, only=failure)
            elif failure.startswith("signed/"):
                # Re-sign each reduced source. Never edit and reserialize a signature.
                identifier = find(candidate, "uniqueIdentifier")
                if identifier is None or identifier.text != find(doc, "uniqueIdentifier").text:
                    return False
                reference = {key: {}}
                if "/cose/" in failure:
                    reference = run(NET, {key: xml(candidate)}, "--mcbor-dcc-encode")
                verdict = {key: {}}
                generated_signatures.exercise(run, xsd, trial, reference, verdict, only=failure)
            else:
                verdict, _ = compare(run, xsd, trial, valid, only=failure)
            return verdict[key].get(failure) is False

        prefix = results / f"generated-{seed}-{key.replace('/', '-')}"
        prefix.with_suffix(".xml").write_text(xml(doc), encoding="utf8")
        original_valid = xsd.validate_tree(doc).is_valid
        minimal, attempts = minimize(doc, reproduces, eligible=lambda d: xsd.validate_tree(d).is_valid == original_valid)
        prefix.with_suffix(".min.xml").write_text(xml(minimal), encoding="utf8")
        record = dict(seed=seed, case=index, property=failure, attempts=attempts,
                      operator=edit.operator if edit else None, path=edit.path if edit else None,
                      originalBytes=len(xml(doc).encode()), reducedBytes=len(xml(minimal).encode()))
        prefix.with_suffix(".json").write_text(json.dumps(record, indent=2), encoding="utf8")
        summary["reductions"].append(record)
    if export:
        browser = {k: dict(family=families[k], xml=xml(doc), valid=valid[k],
                           canonical=encoded.get(k, {}).get("xml"), hex=encoded.get(k, {}).get("hex"))
                   for k, doc in docs.items()}
        variants = {k: dict(xml=xml(e.doc), valid=e.valid, path=e.path, state=e.state) for k, e in edits.items()}
        (results / "generated.json").write_text(json.dumps(dict(seed=seed, cases=browser)), encoding="utf8")
        fixed = {k: dict(xml=xml(doc), valid=True, canonical=encoded.get(k, {}).get("xml"),
                         hex=encoded.get(k, {}).get("hex")) for k, doc in regressions.items()}
        (results / "generated-checks.json").write_text(
            json.dumps(dict(seed=seed, mutations=variants, assessments=signed, regressions=fixed,
                            signedIds=list(sample))), encoding="utf8")
    return summary
