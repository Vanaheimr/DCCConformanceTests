# Mutations and generated certificates

[Documentation](README.md) · [Project overview](../README.md)

## Mutation tests

The suite mutates XML inputs, not implementation source code. Each `mut-`
case changes one aspect of a valid document. The normal profile includes
namespace substitutions at every element and targeted invalid field values.
The extended profile additionally removes and duplicates children, swaps
adjacent elements and adds unexpected attributes. For structural edits whose
legality depends on occurrence and order rules, dcclib evaluates the pinned
PTB schema first. Legal mutations also enter the round-trip matrix.

The [PTB compatibility checks](FINDINGS.md) retain the original upstream
verdicts. The suite checks attachment Base64 independently and retries the
two affected unsigned certificates with the prefixes expected by dcc-js.
The retry must pass XSD, content and cross-reader checks against the original
input. Use `--raw-ptb` to disable both adaptations.

## Generated certificates and reduction

[Phase 20](../suite/generated_suite.py) uses independent random streams per seed and
index. Cases 0–99 retain the original scalar and tabular generator, including
legacy uncertainties, interval bounds and invalid dates, decimals or versions.
[Cases 100–999](../vectors/generated.py) vary Cartesian and polar values, decimal
scale, shared and individual bivariate uncertainties, covariance matrices,
QUDT and SIDF references, correlated constants and nested DCC and D-SI lists.
Each kind of list nests two to five levels deep, including mixed documents.

| Run | Base indices | Certificates | XSD edits | Signed sources |
| --- | --- | ---: | ---: | ---: |
| CI, seed 340 | 0–19 and 100–179 | 100 | 160 | 10 |
| Nightly, workflow run number | 0–999 | 1,000 | 1,800 | 114 |

Both profiles also replay three fixed Nightly regressions independently of the
current seed. Seed 58, case 419 ends a nested complex phase list with `-0.00`.
Seed 59, case 426 puts `-0.000` in the second constant of a hybrid quantity.
Seed 64, case 772 ends the imaginary component list with `-0.00`. The
published 0.6.0 package lost this sign in both XML and mCBOR-DCC.
The checks compare XML, canonical XML and mCBOR-DCC round trips with the
source. Chromium, Firefox and WebKit replay all three examples from the export.

```bash
python conformance.py --suite generated --seed 58 --case 419 --strict
python conformance.py --suite generated --seed 59 --case 426 --strict
python conformance.py --suite generated --seed 64 --case 772 --strict
```

Replay an index with the seed in the report. The same index selects the
same source, edits and signing scenarios. Signing keys are fresh on each run.

```sh
python conformance.py --suite generated --extended --seed 340 --strict --export
node runners/browser.mjs --generated
node runners/wasm.mjs --generated
python conformance.py --suite generated --seed 340 --case 119 --strict --export
node runners/browser.mjs --generated
node runners/wasm.mjs --generated
```

**P2.11** adds [two independent edits](../vectors/generated_mutations.py) to
each new source. One must remain XSD-valid and one must fail. The generator
uses the actual declaration at a particular occurrence to choose optional
or mandatory children, repetition, sequence order, ID syntax, lexical
boundaries and individual list items. The pinned PTB schema, DCC.NET
(tree and stream), DCC.TS, DCC.RS and both browser APIs check the predicted verdict.
These edits test schema validity only. A legal repetition can still change
the dimensions of a covariance matrix.

**P2.12** checks valid base documents against the source after XML
serialization, canonicalization and all nine writer/reader combinations
for each of XML and mCBOR-DCC. Native Rust uses the complete document model.
The source comparison includes attributes, child order, repeated occurrences
and exact decimal strings. The suite compares canonical XML and mCBOR-DCC
bytes for each pair of writers and after binary decoding. The 98 valid CI
sources and three fixed regressions give 909 paths per format. Nightly
runs 8,937 paths per format for 990 valid sources and three regressions.

Seed 340, case 17 checks a shared legacy uncertainty of `0.3000` for
three readings. All uncertainty parameters are shared, so the canonical
XML retains one magnitude. A per-reading distribution instead requires
three magnitudes. Both representations must preserve decimal scale.

A [sample across all ten new families](../suite/generated_signatures.py) is signed
by all three libraries with P-256 in XMLDSig and COSE_Sign. All native readers and all
three browsers check the original with trusted and embedded-only keys,
then reject a one-byte change to the identifier and, for COSE, a changed
signature byte. The altered payload must still pass XSD. These checks
separate integrity and authentication and leave Schematron to its own suite.

## Browser exchange

[The WebAssembly runner](../runners/wasm-generated.mjs) repeats every XSD
verdict and all four browser writer/reader combinations per format with
Rust and TypeScript. It compares each result with the native canonical XML
and binary bytes already checked against the source. It also replays all
native signature scenarios in both browser libraries. Each browser library
then signs the sample itself. [Python](../suite/generated_browser.py)
regenerates each source from the seed, checks the signed XML and exact COSE
payload, and creates the same negative controls as for native signatures.
Both browser libraries and all three native libraries assess each fresh
scenario. Only public SPKIs and signed documents leave the browser.

| Per engine | CI | Nightly |
| --- | ---: | ---: |
| Browser paths per format, including fixed regressions | 404 | 3,972 |
| Native signature scenarios per browser reader | 210 | 2,394 |
| Fresh signature scenarios per browser reader | 140 | 1,596 |
| Native assessments of fresh browser scenarios | 420 | 4,788 |

Each signer supplies three XML and four COSE scenarios per selected source.
`results/wasm.json` reports these counts and errors per engine.

## Export and failure reduction

Export writes `results/generated.json` for the package matrix and
`results/generated-checks.json` for schema edits and public signature
fixtures. A single-case export replaces both. The first two native failures
are reduced by shortening columns together, deleting subtrees and simplifying
values. Trials preserve the XSD verdict and failing property. Signed trials
use newly signed sources. The limit is 40 candidate trials per failure.
See `generated.reductions` and the `results/generated-<seed>-<index>*`
files for the original XML, reduced XML and replay metadata. Browser errors
include the seed and case ID. Reduction runs on native comparisons.
