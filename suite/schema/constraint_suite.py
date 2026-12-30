"""Paired positive and negative checks of schema facets and content models."""
from collections import Counter
from itertools import batched, chain
import json
from pathlib import Path

from lxml import etree as ET

from suite.schema import path_suite
from suite.crypto.signatures import LIBRARY, NET
from vectors.xsd_constraints import Examples, facets, restrictions
from vectors.xsd_structure import structures
from suite.schema.xsd_paths import XS, Schema


def inventory(samples, cases):
    facets_by_type = sorted(restrictions(samples.schema))
    # Three scalar types are only reachable as list items. The correlation
    # list admits both members of the union, with NaN tested separately.
    contexts = {
        "dcc:noWhitespaceStringType": "dcc:charsXMLListType",
        "si:valueContributionMUType": "si:valueContributionMUXMLListType",
        "si:doubleIntervalOneType": "si:valueCorrelationXMLListType",
        "si:doubleNaNType": "si:valueCorrelationXMLListType",
    }
    evidence = []
    for typ, kind, value in facets_by_type:
        target = contexts.get(typ, typ)
        if kind == "enumeration":
            matches = [f"enum/{typ}/{value}"]
        elif typ == "dcc:noWhitespaceStringType":
            matches = [f"list/{target}/split"]
        else:
            matches = [k for k in cases if k.startswith(f"facet/{target}/")]
        if not matches or not all(k in cases for k in matches):
            raise ValueError(f"No probes for {typ} {kind} {value}")
        evidence.append(dict(type=typ, facet=kind, value=value, cases=matches))

    choices = {k.rsplit("/", 1)[0] for k in cases if k.startswith("choice/")}
    roots = {decl.getroottree().getroot() for decl in samples.schema.declarations.values()}
    declared = sum(len(list(root.iter(XS + "choice"))) for root in roots)
    if len(choices) != declared:
        raise ValueError(f"Exercised {len(choices)} of {declared} declared choices")
    return evidence, sorted(choices)


def exercise(run, check, xsd, export, ptb, folder, selected=None):
    samples = Examples(Schema(ptb, folder), path_suite.sources({}))
    cases = {}
    for item in chain(facets(samples), structures(samples)):
        if item.key in cases:
            raise ValueError(f"Duplicate constraint case {item.key}")
        cases[item.key] = item
    evidence, choices = inventory(samples, cases)
    if selected:
        if selected not in cases:
            raise ValueError(f"Unknown XSD constraint case {selected}")
        cases = {selected: cases[selected]}

    # Different particles can yield the same document. Validate each byte
    # sequence once and retain each named expectation in the report.
    unique = {}
    rows = {}
    for key, item in cases.items():
        source = unique.setdefault(item.xml, key)
        if cases[source].valid != item.valid:
            raise ValueError(f"Inconsistent expectations for {source} and {key}")
        rows[key] = dict(input=source, expected=item.valid)
    inputs = {key: xml for xml, key in unique.items()}
    for key, xml in inputs.items():
        verdict = xsd.validate_tree(ET.fromstring(xml.encode()))
        check(f"constraints/xsd/{key}", verdict.is_valid == cases[key].valid, verdict.errors)
    for batch in batched(inputs, 400):
        docs = {k: inputs[k] for k in batch}
        for peer in (NET, LIBRARY, "DCC.RS"):
            for key, result in run(peer, docs, "--validate").items():
                check(f"constraints/{peer}/{key}", result.get("valid") is cases[key].valid, result)
                if peer == NET:
                    check(f"constraints/{peer}/stream/{key}", result.get("streamValid") is cases[key].valid, result)

    summary = dict(cases=len(rows), documents=len(inputs), valid=sum(cases[k].valid for k in inputs),
                   groups=dict(Counter(key.split("/")[0] for key in rows)))
    if not selected:
        summary.update(facets=len(evidence), choices=len(choices))
    report = dict(summary=summary, cases=rows)
    if not selected:
        report.update(facets=evidence, choices=choices)
    Path("results/xsd-constraints.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    if export:
        Path("results/constraint-inputs.json").write_text(json.dumps(inputs), encoding="utf8")
    return summary
