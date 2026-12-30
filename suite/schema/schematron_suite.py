"""Compare PTB, the rc.4 profile and native validators on original and exchanged XML."""
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path
from shutil import rmtree

from lxml import etree as ET

from vectors.schematron import cases

PTB = Path("libs/dcclib/src/dcclib/validation/schema/dcc.sch")
PROFILE = Path("schematron/dcc-3.4.0-rc.4.sch")
SVRL = "{http://purl.oclc.org/dsdl/svrl}"
SCH = "{http://purl.oclc.org/dsdl/schematron}"
# PTB supplies no assertion IDs. Bind the aliases to this reviewed source in document order.
PTB_SHA256 = "3ea0b6596f03639b4cb8687b7172b9a83248c4f094e9cdb2fbef28f53cbf43c4"
ALIASES = """
METHOD-GLOBAL METHOD-LIST METHOD-LIST-MISSING METHOD-LOCAL METHOD-MISSING METHOD-ITEM
SOFTWARE-GLOBAL SOFTWARE-LIST SOFTWARE-LIST-MISSING SOFTWARE-LOCAL SOFTWARE-MISSING SOFTWARE-ITEM
CONDITION-GLOBAL CONDITION-LIST CONDITION-LIST-MISSING CONDITION-LOCAL CONDITION-MISSING CONDITION-ITEM
VERSION ID-UNUSED REF-UNKNOWN LANG-UNKNOWN LANG-INCOMPLETE LANG-REPEATED
LANG-ABSENT DATE-ORDER RELEASE LANG-USED LANG-MANDATORY COUNTRY
REL-LIST-BASE REL-BASE REL-SCALAR REL-LIST REL-RATIO REL-COUNT
MU-COUNT UNIT-SCALAR UNIT-COUNT UNIT-REPEATED UNIT-UNDECLARED UNIT-DEFINITION
UNIT-NAME LANG-DUPLICATE SPACE-VALUES SPACE-UNITS SPACE-LABELS SPACE-DATES
SPACE-EXPANDED SPACE-FACTOR SPACE-PROBABILITY SPACE-DISTRIBUTION SPACE-STANDARD SPACE-MIN
SPACE-MAX SPACE-DCC-DATES SPACE-STATUS SPACE-REFTYPE SPACE-REFID
""".split()
EXTRA = {"MU-PARAMETERS", "REL-PARAMETERS", "REL-SIGN", "SPACE-RELATIVE"}
METROLOGY = set("""
RANGE-COUNT RANGE-ORDER RANGE-EMPTY RANGE-UNITS MU-ORDER MU-OUTSIDE REL-COVERAGE
LIST-UNIT LIST-PHASE SERIES-METADATA SERIES-IDS COMPLEX-COUNT COMPLEX-UNITS COMPLEX-IDS POLAR-SIGN
DEP-COUNT DEP-DUPLICATE DEP-SELF DEP-EXTERNAL CORR-COUNT CORR-DUPLICATE CORR-EXTERNAL
COV-SQUARE COV-DIMENSION COV-DIAGONAL COV-SYMMETRY COV-BOUND COV-PSD COV-PSD-UNKNOWN REGION-PARAMETERS
HYBRID-SI HYBRID-UNITS HYBRID-DIMENSION HYBRID-VALUE HYBRID-COUNT
""".split())
EXTRA |= METROLOGY
# These PTB selectors do not address rc.4 elements. See schematron/INVENTORY.md.
PTB_UNREACHABLE = {"REL-BASE", "REL-SCALAR", "REL-RATIO", "SPACE-DCC-DATES", "SPACE-STATUS"}
INFORMATION = set("""
METHOD-GLOBAL METHOD-LIST METHOD-LOCAL METHOD-ITEM SOFTWARE-GLOBAL SOFTWARE-LIST SOFTWARE-LOCAL SOFTWARE-ITEM CONDITION-GLOBAL CONDITION-LIST CONDITION-LOCAL CONDITION-ITEM
""".split())
WARNINGS = set("SOFTWARE-LIST-MISSING SOFTWARE-MISSING VERSION ID-UNUSED LANG-ABSENT UNIT-REPEATED".split())
WARNINGS.update({"MU-OUTSIDE", "REL-COVERAGE", "DEP-EXTERNAL", "CORR-EXTERNAL", "HYBRID-VALUE"})
WARNINGS.add("COV-PSD-UNKNOWN")


def role(code, upstream):
    if code in INFORMATION:
        return "information"
    if not upstream and code in ("VERSION", "REL-RATIO"):
        return "error" if code == "VERSION" else "warning"
    return "warning" if code in WARNINGS else "error"


def rules(source):
    tree = ET.parse(str(source))
    return [node for node in tree.iter(SCH + "assert", SCH + "report")]


class Profile:
    def __init__(self, path, upstream=False):
        from dcclib.validation import SchematronValidator

        self.upstream = upstream
        self.name = "ptb-upstream" if upstream else "dcc-3.4.0"
        if upstream and sha256(path.read_text("utf8").encode()).hexdigest() != PTB_SHA256:
            raise ValueError(f"{path} changed. Review schematron/INVENTORY.md before assigning PTB rule IDs.")
        nodes = rules(path)
        keys = ALIASES if upstream else [node.get("id") for node in nodes]
        expected = set(ALIASES) if upstream else set(ALIASES) | EXTRA
        if set(keys) != expected or len(keys) != len(expected):
            raise ValueError(f"Incomplete or duplicate {self.name} rule IDs")
        self.lookup = {}
        for node, code in zip(nodes, keys, strict=True):
            if node.get("role") != role(code, upstream):
                raise ValueError(f"Unexpected role for {self.name}/{code}")
            self.lookup[node.getparent().get("context"), node.get("test")] = code
        if len(self.lookup) != len(keys):
            raise ValueError("Ambiguous Schematron rule mapping")
        # dcclib's convenience result omits assertion IDs. Read the actual SVRL,
        # retaining both failed assertions and successful reports.
        self.processor = SchematronValidator.from_file(str(path)).xslt_processor

    def evaluate(self, xml):
        result = ET.fromstring(self.processor.transform_str(xml).encode())
        if result.tag != SVRL + "schematron-output":
            raise ValueError("Expected SVRL schematron-output")
        findings = []
        context = None
        for node in result:
            if node.tag == SVRL + "fired-rule":
                context = node.get("context")
            if node.tag not in (SVRL + "failed-assert", SVRL + "successful-report"):
                continue
            code = self.lookup[context, node.get("test")] if self.upstream else node.get("id")
            findings.append(dict(id=code, role=node.get("role"), location=node.get("location"),
                                 message=" ".join("".join(node.find(SVRL + "text").itertext()).split())))
        return findings


class UnknownCase(ValueError):
    pass


def matches(findings, verdict):
    """Compare every occurrence independently of the Schematron pattern traversal order."""
    def sorted_rows(rows):
        return sorted(rows, key=lambda row: (row["id"], row["role"], row["location"], row["message"]))

    return (verdict.get("isValid") is (not any(f["role"] == "error" for f in findings))
            and sorted_rows(verdict["findings"]) == sorted_rows(findings))


def interop(run, check, inputs, results, folder, profile, model=False):
    if not inputs:
        return {}
    paths = {}
    mode = "model" if model else "xml"
    peers = ("DCC.NET", "DCC.TS", "DCC.RS")
    for writer in peers:
        if not model:
            bundled = run(writer, {"profile": ""}, "--schematron-profile")["profile"]
            check(f"schematron/{writer}/profile",
                  isinstance(bundled, str) and bundled.replace("\r\n", "\n") == PROFILE.read_text("utf8"),
                  "The library must embed the exact reviewed .sch source")
        original = run(writer, inputs, "--schematron", "--model" if model else "--exchange")
        exchanged = {key: row["xml"] for key, row in original.items() if row.get("xml")}
        paths_to_check = {writer: original}
        for reader in peers:
            if reader != writer:
                paths_to_check[f"{writer}->{reader}"] = (
                    run(reader, exchanged, "--schematron", *(["--model"] if model else [])) if exchanged else {})
        if folder and writer in ("DCC.NET", "DCC.RS"):
            peer = "dotnet" if writer == "DCC.NET" else "rust"
            (folder / f"{peer}-{mode}.json").write_text(json.dumps(exchanged), encoding="utf8")
        for path, observations in paths_to_check.items():
            passed = expected_count = refused = refusal_count = 0
            for key, xml in inputs.items():
                rejects = model and results[key]["tsRejectsInterval"]
                if rejects and path.startswith("DCC.TS->"):
                    continue  # No TS model can be serialized. The XML exchange is still mandatory.
                verdict = observations.get(key, {})
                if rejects and path.endswith("DCC.TS"):
                    refusal_count += 1
                    ok = (verdict.get("code") == "ERR_DSI_QUANTITY_INVALID"
                          and "}realInterval" in verdict.get("error", "") and "xml" not in verdict)
                    check(f"schematron/interval-rejection/{path}/{key}", ok, verdict.get("code"))
                    refused += ok
                    continue
                expected_count += 1
                expected = results[key]["dcc-3.4.0"]["findings"]
                ok = matches(expected, verdict)
                if model:
                    # Models may change formatting. Independently validate the serialized model's findings.
                    ok = ok and bool(verdict.get("xml")) and matches(profile.evaluate(verdict["xml"]), verdict)
                elif path == writer:
                    ok = (ok and key in exchanged and
                          ET.canonicalize(xml, rewrite_prefixes=True) ==
                          ET.canonicalize(exchanged[key], rewrite_prefixes=True))
                check(f"schematron/{mode}/{path}/{key}", ok,
                      dict(expected=expected, actual=verdict.get("error", verdict.get("findings")),
                           isValid=verdict.get("isValid")))
                passed += ok
            if expected_count:
                paths[f"{mode}/{path}"] = dict(passed=passed, expected=expected_count)
            if refusal_count:
                paths[f"interval-rejection/{path}"] = dict(passed=refused, expected=refusal_count)
    return paths


def exercise(run, check, xsd, export=False, case_id=None):
    selected = [row for row in cases() if case_id is None or row.key == case_id]
    if not selected:
        raise UnknownCase(f"Unknown Schematron case {case_id!r}")
    if len({row.key for row in selected}) != len(selected):
        raise ValueError("Duplicate Schematron case ID")
    profiles = (Profile(PTB, True), Profile(PROFILE))
    folder = Path("results/schematron")
    if export:
        if folder.exists():
            rmtree(folder)
        folder.mkdir(parents=True)
    results = {}
    inputs = {}
    differences = []
    counts = {p.name: Counter() for p in profiles}
    for row in selected:
        xml = ET.tostring(row.document, encoding="unicode")
        inputs[row.key] = xml
        if export:
            (folder / f"{row.key}.xml").write_text(xml, "utf8")
        verdict = xsd.validate_tree(ET.fromstring(xml.encode()))
        check(f"schematron/{row.key}/xsd", verdict.is_valid, verdict.errors)
        results[row.key] = dict(xsdValid=verdict.is_valid, model=row.model, tsRejectsInterval=row.ts_rejects_interval)
        observations = []
        for profile in profiles:
            codes = row.upstream if profile.upstream else row.local
            expected = sorted((code, role(code, profile.upstream)) for code in codes)
            findings = profile.evaluate(xml)
            actual = sorted((f["id"], f["role"]) for f in findings)
            observations.append([pair for pair in actual if pair[0] != "VERSION"])
            counts[profile.name].update(f["id"] for f in findings)
            check(f"schematron/{row.key}/{profile.name}",
                  actual == expected and all(f["location"] and f["message"] for f in findings),
                  dict(expected=expected, actual=actual))
            results[row.key][profile.name] = dict(expected=expected, findings=findings)
        if observations[0] != observations[1]:
            differences.append(row.key)
    if case_id is None:
        # A missing schemaVersion is XSD-invalid. Test the local guard in isolation.
        for profile in profiles:
            excluded = PTB_UNREACHABLE if profile.upstream else {"VERSION"}
            reachable = set(profile.lookup.values()) - excluded
            observed = counts[profile.name].keys()
            check(f"schematron/coverage/{profile.name}", observed == reachable,
                  dict(missing=sorted(reachable - observed), unexpected=sorted(observed - reachable)))
    target = folder if export else None
    paths = interop(run, check, inputs, results, target, profiles[1])
    models = {row.key: inputs[row.key] for row in selected if row.model}
    paths.update(interop(run, check, models, results, target, profiles[1], model=True))
    print(f"Schematron | {len(counts[profiles[0].name])} PTB and "
          f"{len(counts[profiles[1].name])} local checks produced findings | "
          f"{sum(p['passed'] for p in paths.values())}/{sum(p['expected'] for p in paths.values())} native checks")
    return dict(counts=counts, cases=results, differencesBeyondVersion=differences, interop=paths,
                metrology=dict(cases=sum(row.key.startswith("met-") for row in selected),
                               rules=len(METROLOGY), observed=len(METROLOGY.intersection(counts[profiles[1].name])),
                               rejectedIntervals=sum(row.ts_rejects_interval for row in selected)),
                ruleCounts={p.name: len(p.lookup) for p in profiles})
