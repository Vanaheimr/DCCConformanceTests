# Schema coverage

[Documentation](README.md) · [Project overview](../README.md)

## XSD paths and data preservation

[The inventory](../suite/schema/xsd_paths.py) starts at the DCC root and resolves the pinned
DCC, D-SI and XMLDSig schemas offline. The graph has 839 transitions across
136 states including its entry point. A transition identifies an element,
attribute or wildcard within its parent type. Shared types can occur in many
contexts. The graph retains recursion. Stopping each branch at the first
repeated type yields 3,989,636 paths including the back edges. Wildcards are
one slot each. This describes structural reachability, independent of which
combinations of values and choices form valid documents.

[The path suite](../suite/schema/path_suite.py) uses valid XML round-trip cases, all frozen
inputs and the positive uncertainty cases. The regular run covers 2,369 concrete
paths and all 839 transitions. The suite requires 450 DCC, 320 D-SI and 68
XMLDSig transitions plus the entry point. Removing any
[baseline path](../vectors/xsd-coverage.txt) fails the run. The report lists
missing transitions by type in `gaps`.
A gap means the corpus lacks evidence for that field.

For each implementation the matrix tracks acceptance by the model reader,
XML writing, canonical output, mCBOR-DCC decoded and re-encoded by the peer,
and P-256 XMLDSig and COSE verified by the peer. The XMLDSig test signs the
model output and removes exactly one new signature after verification. Already
signed inputs skip that channel. Browser checks compare XML and binary output
and binary decoding against the checked .NET results in three engines.

Every reconstructed document is checked against the **source**. Indexed paths
locate removed, added or changed attributes, children and values, including
content inside wildcards. The comparison preserves row order and decimal scale.
It ignores namespace spelling, formatting between elements, the schema location
hint and order inside the administrative `xs:all`. In D-SI real lists a single
uncertainty token can represent the same value in every row. The separate
golden comparisons still require the exact canonical spelling and bytes.

```sh
python conformance.py --suite paths --strict --export
node runners/browser.mjs --paths
python -m suite.schema.xsd_paths --observed > results/xsd-coverage.csv
python -m suite.schema.xsd_paths --missing --contains /si:unitPidQUDT > results/missing-qudt.csv
```

CI and Nightly publish `results/xsd-paths.json` and the observed CSV. Each
cell gives passing / tested documents containing the path. Blank cells have
no evidence. A failed document counts against every path it exercises. Use
`losses` for the precise differences and `cases` for the individual verdicts.
Omit both CSV filters to stream the entire finite inventory. The observed
view also retains deeper paths from actual recursive instances.

### Complex quantities, constants and nested lists

[The 44 measurement documents](../vectors/measurements.py) exercise the same
source checks through both implementations and all three Playwright engines.
The two writers must also agree byte for byte on canonical XML and mCBOR-DCC.

| Family | What must survive |
| --- | --- |
| Cartesian and polar values | Component identifiers, signs, decimal scale, phase units, labels and timestamps in scalar, row and XMLList form |
| Bivariate and joint uncertainty | Ellipsoidal and rectangular regions, component dependencies, shared and overridden uncertainty, and 2×2 and 4×4 covariance matrices with mixed phase units |
| Constants | Standard uncertainties, distribution parameters and degrees of freedom, ordered correlation targets and coefficient scale |
| Nested lists | Recursive DCC and D-SI lists, references across channels, indices, row overrides and quantities used as method parameters |
| Identifiers | All 18 concrete QUDT/SIDF substitutions for quantity kind, unit and phase unit in individual, shared and XMLList positions |

The PID tests check identifiers as XML and wire data offline. They make no
claim about resolution by an external vocabulary service. The covariance
examples test data preservation. The separate Schematron suite checks
metrological constraints.

[Another 32 documents](../vectors/dsi_paths.py) exercise the last 60 D-SI
transitions. They cover hybrid representations, univariate and multivariate
dependencies, all six locations for historic regions in both shapes, and
deprecated fields including the exact `measurementUncertaintyUnivaraite`
spelling. These inputs also require byte agreement between the writers.
An additional probe distinguishes an empty `listBivariateUnc` from its absence.
Full D-SI transition coverage is a property of the type graph. Recursive
paths, combinations of choices and value constraints remain separate issues.

### DCC references, measurement context and XML extensions

[The 26 DCC documents](../vectors/dcc_paths.py) reach the remaining 199 DCC
transitions. They attach measurement context to the results collection, a
single measurement result, a quantity and a list. Other cases include owners,
responsible persons, instrument specifications, reference certificates,
formula domains, uncertainty models and interleaved rich content. The
[reference tests](../tests/test_dcc_paths.py) check every ID and ordered reference
list against the decoded CBOR and resolve targets within the original document.

The pinned DCC schema gives `dcc:xml` and `dcc:mathml` a strict, optional
`##other` wildcard. The positive cases exercise an imported D-SI element and
empty wrappers. The suite rejects an undeclared foreign root and a MathML
element without a schema declaration. Coverage of the wrapper makes no claim
about evaluating MathML expressions.

### XMLDSig structures and verification

[Eleven documents](../vectors/xmldsig_paths.py) exercise all 68 XMLDSig
transitions. They cover key representations, X.509 data, a local retrieval
target, mixed content in objects, reference attributes and algorithm
parameters. The [wire tests](../tests/test_xmldsig_paths.py) reconstruct the
entire CBOR map from the unsigned voltage fixture and the original XML
signature block. Both writers must preserve the block byte for byte.

The [golden suite](../vectors/golden/README.md#xmldsig-fixtures) checks each
signature separately with the pinned Ed25519 public key. Nine documents
keep the original signed data. Two change `SignedInfo` and must fail
verification despite passing the XSD. Transporting key metadata, XPath text
or algorithm parameters implies no trust or support for their execution.

The path suite also runs 88 structural mutations against the reference
schema, both DCC readers, the .NET stream validator and all three browsers.
Examples include a missing phase, conflicting PID alternatives, incomplete
covariance cells and misplaced list members. These inputs never contribute
to positive path coverage.

## XSD facets and combinations

The [constraint suite](../suite/schema/constraint_suite.py) uses the pinned schemas and
short examples of each field from the [path corpus](../suite/schema/path_suite.py). It
derives expected outcomes before running any reader. The same 2,704 cases
run in CI and Nightly. Some operations yield byte-identical XML, so each
validator checks 2,580 distinct certificates (1,146 valid, 1,434 invalid).
Validation covers the PTB reference, DCC.NET document and stream readers,
DCC.TS in Node, Chromium, Firefox and WebKit.

| Area | Coverage |
| --- | --- |
| [Facets](../vectors/xsd_constraints.py) | All 54 explicit declarations, including 31 enumeration values, 20 patterns, a minimum list length and both inclusive bounds. |
| Numbers | The two endpoints of the correlation interval, adjacent binary64 values inside and outside, and the separate `NaN` union member. Lexical probes cover signs, exponents, scale, probabilities, coverage factors, degrees of freedom and historical uncertainty types. |
| Lists and built-ins | Empty and whitespace-separated lists, invalid middle items for constrained types, calendar dates, time zone limits, durations, integer signs, identifiers, Boolean and Base64 forms. The [scalar test](../tests/test_constraints.py) also isolates the whitespace-free token pattern before list splitting. |
| [Choices](../vectors/xsd_structure.py) | All 48 declared choices. Each arm alone, empty and repeated selections, every distinct pair and both orders for repeatable pairs. This includes the named primitive group and the signature property inside an XMLDSig wildcard. |
| Siblings | 94 combinations across nine types, including all four lower and upper interval endpoint combinations for both scalar and list values. |
| Order and multiplicity | Full sequences, adjacent swaps, zero and two occurrences of direct fields, substitution groups, repeated sequences, and every pair swap, reversal and optional-field subset in the administrative `xs:all`. |

These are schema verdicts. For example, a valid XMLList may still have the
wrong length for a measurement series. The tests omit optional ID and
reference attributes when assembling subtrees from different documents.
The [path suite](#xsd-paths-and-data-preservation) separately checks model
round trips and the metrology suites check domain rules. The matrix samples
recursive structures and unbounded repetitions at finite depths.

```sh
python conformance.py --suite constraints --strict --export
node runners/browser.mjs --constraints
python conformance.py --suite constraints --case choice/si:hybridType/0/pair-0-1 --strict
```

`results/xsd-constraints.json` maps each case to its expected verdict and
input ID. The full report includes the facet inventory and choice IDs.
With `--export`, find the exact XML by input ID in
`results/constraint-inputs.json`. The main report records reader failures
by input ID. A single-case replay omits full-matrix coverage totals.
