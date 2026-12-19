# Digital Calibration Certificate Conformance Tests

[![CI](https://github.com/Vanaheimr/DCCConformanceTests/actions/workflows/ci.yml/badge.svg)](https://github.com/Vanaheimr/DCCConformanceTests/actions/workflows/ci.yml)
[![Nightly](https://github.com/Vanaheimr/DCCConformanceTests/actions/workflows/nightly.yml/badge.svg)](https://github.com/Vanaheimr/DCCConformanceTests/actions/workflows/nightly.yml)

This suite targets **DCC 3.4.0 only**. The exact baseline is the PTB
[3.4.0-rc.4 tag](https://gitlab1.ptb.de/d-ptb/dcc/xsd-dcc/-/tree/v3.4.0-rc.4)
with D-SI 2.3.0. Results apply to that release candidate. Moving to a final
release requires updating the schema pin, version guard and fixtures together.

## What runs

| Implementation | Role |
| --- | --- |
| [DCC.NET](https://github.com/Vanaheimr/DCC.NET) | Validate XML, parse and serialize the certificate model |
| [DCC.TS](https://github.com/Vanaheimr/DCC.TS) | Validate XML, parse and serialize the certificate model |
| [PTB dcclib](https://gitlab1.ptb.de/d-ptb/dcc/dcclib) | Validate inputs and every serialized document against the PTB XSD using lxml |
| [PTB dcc-js](https://gitlab1.ptb.de/d-ptb/dcc/development/dcc-js) | Read and write valid certificates in both directions with the two Vanaheimr libraries |

[MetrologicalCBOR.NET](https://github.com/Vanaheimr/MetrologicalCBOR.NET) is a build dependency of DCC.NET.
The suite compares both bundled DCC schemas with the independent PTB checkout and
checks that the bundled D-SI and XMLDSig schemas agree across libraries. Validation
uses local imports. No certificate is sent to a service.

## Shared vectors

The [shared certificate](vectors/certificate.xml) contains a bilingual report,
a meter with an XML ID and a leap-day calibration. Both libraries receive the
same XML. The suite compares the certificate ID, result counts per group and
ordered scalar values and units from each native model with the input XML.
The minimal examples from both upstream libraries remain separate test cases.

- [Scalar readings](vectors/readings.json) include signed values, SI prefixes,
  a number beyond JavaScript's safe integer range and a scale of 28.
  Both implementations encode the parsed readings as Metrological CBOR
  tag 44252. Each must match the [fixed bytes](vectors/mcbor.json), and each
  decodes the other's output back to the exact decimal string and unit.
  These bytes were captured from agreeing encoders. They are regression
  fixtures, not a normative PTB specification.
- [Quantity fragments](vectors/quantities.json) cover Cartesian and polar
  complex numbers, uncertainty, intervals, constants, lists and hybrid quantities.
- [Generated cases](vectors/__init__.py) include multiple results, references,
  attachments, language codes, namespace aliases, dates and coverage limits.
  Cases prefixed with `lexical-` check XSD acceptance only, including NaN
  and numbers outside the common decimal range.

Every schema-valid writer output passes through both other readers and their
serializers. The comparison preserves sequence order, namespace URIs, attributes
and leaf text. It ignores indentation, namespace prefixes, comments and
`xsi:schemaLocation`. Children of `administrativeData` may be reordered
under the schema's `xs:all` rule.

## XML signatures

[Signature tests](signatures.py) exchange signed certificates in both directions.
[DCC.NET](runners/net/SignatureTests.cs) uses its native XMLDSig API for
ECDSA and ML-DSA. For Ed25519 and Ed448 a [fixture adapter](runners/net/EdFixtures.cs)
uses Bouncy Castle for EdDSA and .NET for exclusive canonicalization.
For these dual signatures the adapter checks the EdDSA component and the
native DCC.NET verifier checks the ML-DSA component. The pinned
DCC.TS library models signature elements but has no signing API. Its
[TypeScript test adapter](runners/signatures.mts) uses the DCC.TS certificate
model and validator, xml-crypto for exclusive canonicalization and
[Node crypto](https://nodejs.org/api/crypto.html) for signing and verification.

| Profile | Signature | Reference digest |
| --- | --- | --- |
| Classical | ECDSA P-256, SHA-256, IEEE P1363 | SHA-256 |
| Classical | ECDSA P-384, SHA-384, IEEE P1363 | SHA-384 |
| Classical | ECDSA P-521, SHA-512, IEEE P1363 | SHA-512 |
| Classical | Ed25519 | SHA-256 |
| Classical | Ed448 | SHA-512 |
| Post-quantum | ML-DSA-44 | SHA-256 |
| Post-quantum | ML-DSA-65 or ML-DSA-87 | SHA-512 |

CI runs all eight single-signature profiles plus P-256 with ML-DSA-65.
Nightly pairs **each of the five classical algorithms with each of the
three ML-DSA variants**. For each of these 15 pairs, each implementation
produces both signatures itself and both implementations also co-sign the
same certificate in both orders. The first signer contributes the classical
signature and the second contributes ML-DSA. Both readers check all four
outputs. The report lists these eight paths per pair under `signaturePaths`.

The EdDSA methods use the pure [RFC 9231 identifiers](https://www.rfc-editor.org/rfc/rfc9231.html#section-2.3.12).
The reference digest applies to the XML payload. The adapter signs canonical
SignedInfo directly with EdDSA. The suite also checks the decoded classical
signature lengths of 64, 96, 132, 64 and 114 bytes in table order.

The hybrid fixture uses
XPath Filter 2.0 with `subtract /*/ds:Signature`. The adapter accepts only
the fixture's exact SignedInfo structure. Its algorithm URIs follow the
pinned DCC.NET implementation. This is an interop test for that profile,
not a general XMLDSig verifier or a PTB endorsement of the algorithms.

Each verifier receives independent public-key inputs and checks the original
XML without reformatting it. Cases cover wrong keys, changed measurement
values and decimal scale, corrupted signature bytes, missing hybrid components
and policies requiring post-quantum or hybrid protection. Keys are ephemeral.
`--export` writes signed documents and public SPKI values under
`results/signatures/`. The suite does not establish X.509 chain trust or
test atomic composite signatures.

## Schematron and metrology

The [domain checks](domain_checks.py) compile the pinned
[dcclib Schematron source](libs/dcclib/src/dcclib/validation/schema/dcc.sch)
with SaxonC. Six XSD-valid documents exercise global and local methods,
influence conditions, software warnings and release strings. The rules
still expect schema version 3.3.0. Their version warning is excluded from
the selected assertions. All input certificates remain 3.4.0-rc.4. These
checks do not establish full 3.4.0 Schematron conformance.

Both implementations convert scalar readings to volts, amperes and watts
and must reject incompatible dimensions. Decimal expectations cover SI
prefixes and precision boundaries. DCC.NET additionally evaluates a three-point
calibration curve at endpoints, a knot and midpoints. Checks include
correction sign, kV scaling, uncertainty in quadrature, range limits and
unit mismatches. The pinned DCC.TS has no corresponding curve API.

## Mutation tests

The suite mutates XML inputs, not implementation source code. Each `mut-`
case changes one aspect of a valid document. The normal profile includes
namespace substitutions at every element and targeted invalid field values.
The extended profile additionally removes and duplicates children, swaps
adjacent elements and adds unexpected attributes. For structural edits whose
legality depends on occurrence and order rules, dcclib evaluates the pinned
PTB schema first. Legal mutations also enter the round-trip matrix.

See [observed differences](FINDINGS.md) for reproduction commands and the
exact cases that currently disagree.

## Run locally

Use Git, Python 3.14, Node.js 26 with npm and the .NET 11 SDK.
From the repository root, initialize the pinned sources and create a virtual environment.

```sh
git submodule sync
git submodule update --init
python -m venv .venv
```

Activate with `.venv\Scripts\Activate.ps1` in PowerShell or
`source .venv/bin/activate` in Bash on Linux. Then run

```sh
python build.py
python -m unittest discover -s tests
python conformance.py
python conformance.py --extended
python conformance.py --case beyond-js-integer --export
python conformance.py --suite signatures --require-pq --export
python conformance.py --suite signatures --extended --require-pq --export
python conformance.py --suite schematron
python conformance.py --suite metrology
python conformance.py --extended --strict
```

The build installs Python dependencies, runs `npm ci` in each Node project
and builds the .NET adapter. Repeat it after changing submodule revisions.
Once built, both profiles run offline. New failures exit nonzero. Known
deviations remain visible with `passed: false` and status `known`. Use
`--strict` to fail on them as well. Each completed run replaces
`results/report.json` with revisions, vector IDs, expected validity, verdicts
and details. Use `--case ID` to replay even an extended case. Use `--export`
to write selected XML files under `results/inputs/`.

The default run includes all suites. Use `--suite xml` for the XML and
CBOR matrix alone. On hosts without native .NET ML-DSA support the report
lists the skipped .NET PQ group. Node still exercises all profiles and
all five classical methods run in both directions. Use `--require-pq` to make this gap fatal.

## GitHub Actions

- [CI](.github/workflows/ci.yml) runs the pinned suite on Ubuntu 26.04 and Windows
  for pushes and pull requests to `master`.
  The Linux job requires native .NET ML-DSA support.
- [Nightly](.github/workflows/nightly.yml) runs at 03:37 UTC on both platforms.
  It updates the five implementation and dependency checkouts to their remote
  default branches for that run, keeps the PTB XSD pinned and adds the full
  structural mutation matrix and 32 decimal scale cases.

Each run resolves submodule commits once on Ubuntu and transfers them to both
test jobs as Git bundles. Windows needs no direct connection to the PTB GitLab
server. Both jobs check the pinned revisions, including the PTB XSD on Nightly.
Both workflows support manual dispatch, annotate known deviations and retain
JSON reports and XML inputs for 14 days.

## Other readers considered

[Awazira.PDF](https://awazira.com/products/pdf/docs/industrial/conformity)
documents a DCC 3.4.0 reader. Its handling of the exact release candidate
needs verification before adding it. The published examples for
[Siemens PyDCC](https://github.com/siemens/pydcc) and
[MZW-DCC](https://github.com/Zwernemann/MZW-DCC) do not establish support
for this baseline. None of these candidates contributes to the verdicts.
