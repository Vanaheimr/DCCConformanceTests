# Digital Calibration Certificate Conformance Tests

[![CI](https://github.com/Vanaheimr/DCCConformanceTests/actions/workflows/ci.yml/badge.svg)](https://github.com/Vanaheimr/DCCConformanceTests/actions/workflows/ci.yml)
[![Nightly](https://github.com/Vanaheimr/DCCConformanceTests/actions/workflows/nightly.yml/badge.svg)](https://github.com/Vanaheimr/DCCConformanceTests/actions/workflows/nightly.yml)

This suite targets **DCC 3.4.0 only**. The exact baseline is the PTB
[3.4.0-rc.4 tag](https://gitlab1.ptb.de/d-ptb/dcc/xsd-dcc/-/tree/v3.4.0-rc.4)
with D-SI 2.3.0. Results apply to that release candidate. Moving to a final
release requires updating the schema pin, version guard and fixtures together.

The [roadmap](ROADMAP.md) tracks completed phases, open issues and proposals for future work.

## What runs

| Implementation | Role |
| --- | --- |
| [DCC.NET](https://github.com/Vanaheimr/DCC.NET) | Validate, round-trip, sign and verify DCC-XML and binary `mCBOR-DCC (v1)` (`COSE_Sign` Tag `98`) |
| [DCC.TS](https://github.com/Vanaheimr/DCC.TS) | Validate, round-trip, sign and verify DCC-XML and binary `mCBOR-DCC (v1)` (`COSE_Sign` Tag `98`) in Node and browsers |
| [DCC.RS](https://github.com/Vanaheimr/DCC.RS) | [Scalar XML and binary measurements, first-order GUM](#rust-interoperability) |
| [PTB dcclib](https://gitlab1.ptb.de/d-ptb/dcc/dcclib) | Validate inputs and serialized documents against the PTB XSD using lxml, with an additional lexical check for Base64 attachments |
| [PTB dcc-js](https://gitlab1.ptb.de/d-ptb/dcc/development/dcc-js) | Exchange valid certificates with both Vanaheimr libraries, retrying two known namespace failures with equivalent prefixes |

[MetrologicalCBOR.NET](https://github.com/Vanaheimr/MetrologicalCBOR.NET) is a build dependency of DCC.NET.
The runners also exchange `COSE_Sign` envelopes with [COSE.NET](libs/COSE.NET)
and [@vanaheimr/cose](https://www.npmjs.com/package/@vanaheimr/cose).
DCC.NET implements the envelope independently of COSE.NET. DCC.TS 0.6.0
uses COSE.TS 0.21.0 directly, so the standalone COSE.TS 0.17.0 runner
checks compatibility across versions. See the [crypto API comparison](CRYPTO.md).

The suite compares both bundled DCC schemas with the independent PTB checkout and
checks that the bundled D-SI and XMLDSig schemas agree across libraries. Validation
uses local imports. No certificate is sent to a service.

## Rust interoperability

The [native Rust adapter](runners/rust) joins the default CI and Nightly runs.
Use `python conformance.py --suite rust --strict` to run it separately.
Add `--export` to save the adapter inputs in `results/rust.json`.

- DCC.RS exchanges 15 single-reading certificates and their binary measurements
  with DCC.NET and DCC.TS in both directions. The Rust writer rebuilds the
  `si:real` subtree from the decoded bytes. Each XML result must pass the PTB
  XSD and match the original document, including its administrative metadata.
- All three implementations encode and re-encode deterministic CBOR tag 44252.
  The [13 scalar fixtures](vectors/mcbor.json) cover scale, prefixes and precision.
  Two independent CBOR constructions cover standard and expanded uncertainty.
- The [GUM reference](vectors/gum.py) supplies 34 models, including 17 invalid
  inputs. `--extended` adds 26 Gram matrices. Checks cover scalar and joint
  propagation, exact variances and signed cross-covariances.

This first Rust profile reads a subset of DCC 3.4.0-rc.4. Full XSD validation
is performed by dcclib. Whole-document mCBOR-DCC, signatures and browser
execution remain outside the Rust profile.

## Shared vectors

The [shared certificate](vectors/certificate.xml) contains a bilingual report,
a meter with an XML ID and a leap-day calibration. Both libraries receive the
same XML. The suite compares the core administrative metadata (country,
languages, dates, location, software, items, responsible persons), result
counts per group, attachments (`byteData`) and full typed quantity models
(scalar reals with uncertainties, intervals, complex numbers, constants, lists,
hybrids, `noQuantity`, `charsXMLList`, and `refId` links) from each native
model with the input XML.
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

## XSD paths and data preservation

[The inventory](xsd_paths.py) starts at the DCC root and resolves the pinned
DCC, D-SI and XMLDSig schemas offline. The graph has 839 transitions across
136 states including its entry point. A transition identifies an element,
attribute or wildcard within its parent type. Shared types can occur in many
contexts. The graph retains recursion. Stopping each branch at the first
repeated type yields 3,989,636 paths including the back edges. Wildcards are
one slot each. This describes structural reachability, independent of which
combinations of values and choices form valid documents.

[The path suite](path_suite.py) uses valid XML round-trip cases, all frozen
inputs and the positive uncertainty cases. The regular run covers 2,369 concrete
paths and all 839 transitions. The suite requires 450 DCC, 320 D-SI and 68
XMLDSig transitions plus the entry point. Removing any
[baseline path](vectors/xsd-coverage.txt) fails the run. The report lists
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
python xsd_paths.py --observed > results/xsd-coverage.csv
python xsd_paths.py --missing --contains /si:unitPidQUDT > results/missing-qudt.csv
```

CI and Nightly publish `results/xsd-paths.json` and the observed CSV. Each
cell gives passing / tested documents containing the path. Blank cells have
no evidence. A failed document counts against every path it exercises. Use
`losses` for the precise differences and `cases` for the individual verdicts.
Omit both CSV filters to stream the entire finite inventory. The observed
view also retains deeper paths from actual recursive instances.

### Complex quantities, constants and nested lists

[The 44 measurement documents](vectors/measurements.py) exercise the same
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

[Another 32 documents](vectors/dsi_paths.py) exercise the last 60 D-SI
transitions. They cover hybrid representations, univariate and multivariate
dependencies, all six locations for historic regions in both shapes, and
deprecated fields including the exact `measurementUncertaintyUnivaraite`
spelling. These inputs also require byte agreement between the writers.
An additional probe distinguishes an empty `listBivariateUnc` from its absence.
Full D-SI transition coverage is a property of the type graph. Recursive
paths, combinations of choices and value constraints remain separate issues.

### DCC references, measurement context and XML extensions

[The 26 DCC documents](vectors/dcc_paths.py) reach the remaining 199 DCC
transitions. They attach measurement context to the results collection, a
single measurement result, a quantity and a list. Other cases include owners,
responsible persons, instrument specifications, reference certificates,
formula domains, uncertainty models and interleaved rich content. The
[reference tests](tests/test_dcc_paths.py) check every ID and ordered reference
list against the decoded CBOR and resolve targets within the original document.

The pinned DCC schema gives `dcc:xml` and `dcc:mathml` a strict, optional
`##other` wildcard. The positive cases exercise an imported D-SI element and
empty wrappers. The suite rejects an undeclared foreign root and a MathML
element without a schema declaration. Coverage of the wrapper makes no claim
about evaluating MathML expressions.

### XMLDSig structures and verification

[Eleven documents](vectors/xmldsig_paths.py) exercise all 68 XMLDSig
transitions. They cover key representations, X.509 data, a local retrieval
target, mixed content in objects, reference attributes and algorithm
parameters. The [wire tests](tests/test_xmldsig_paths.py) reconstruct the
entire CBOR map from the unsigned voltage fixture and the original XML
signature block. Both writers must preserve the block byte for byte.

The [golden suite](vectors/golden/README.md#xmldsig-fixtures) checks each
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

The [constraint suite](constraint_suite.py) uses the pinned schemas and
short examples of each field from the [path corpus](path_suite.py). It
derives expected outcomes before running any reader. The same 2,704 cases
run in CI and Nightly. Some operations yield byte-identical XML, so each
validator checks 2,580 distinct certificates (1,146 valid, 1,434 invalid).
Validation covers the PTB reference, DCC.NET document and stream readers,
DCC.TS in Node, Chromium, Firefox and WebKit.

| Area | Coverage |
| --- | --- |
| [Facets](vectors/xsd_constraints.py) | All 54 explicit declarations, including 31 enumeration values, 20 patterns, a minimum list length and both inclusive bounds. |
| Numbers | The two endpoints of the correlation interval, adjacent binary64 values inside and outside, and the separate `NaN` union member. Lexical probes cover signs, exponents, scale, probabilities, coverage factors, degrees of freedom and historical uncertainty types. |
| Lists and built-ins | Empty and whitespace-separated lists, invalid middle items for constrained types, calendar dates, time zone limits, durations, integer signs, identifiers, Boolean and Base64 forms. The [scalar test](tests/test_constraints.py) also isolates the whitespace-free token pattern before list splitting. |
| [Choices](vectors/xsd_structure.py) | All 48 declared choices. Each arm alone, empty and repeated selections, every distinct pair and both orders for repeatable pairs. This includes the named primitive group and the signature property inside an XMLDSig wildcard. |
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

## Golden vectors and byte comparisons

The [language-neutral corpus](vectors/golden/README.md) contains 111 complete
certificates, five COSE messages and their exact signing inputs. Its
[versioned manifest](vectors/golden/manifest.json) records file sizes,
SHA-256 digests, public keys and expected outcomes. CI reads these files
without regenerating them. They describe the project's
[canonical XML and mCBOR-DCC profile](MCBOR-DCC.md).

Both DCC libraries read each original XML, canonical XML and binary file
and reproduce **both** expected output files. The [differential checks](mcbor_suite.py)
also compare both writers directly across 54 documents in CI and 116 in
Nightly. Each reader re-encodes the other writer's canonical XML and binary
output. Mismatches identify the first differing byte, the lengths and a
short excerpt from each side. CBOR diagnostics include the reference path
when available.

The signed examples cover Ed25519, ES256, ML-DSA-65, dual ES256 + ML-DSA-65
and the atomic ML-DSA-65 + ECDSA P-256 composite. COSE.NET and COSE.TS
also verify the four integer-label examples and reject modified copies.
The [reference checks](golden.py) compare the attached payload, protected
headers and reconstructed [COSE signing inputs](https://www.rfc-editor.org/rfc/rfc9052.html#section-4.4)
for fresh multi-writer profiles, including sequential co-signing. Fresh
keys and randomized signatures may differ. The public Ed25519 fixture
reproduces the entire COSE message, XMLDSig canonical `SignedInfo` and
signature bytes. Chromium, Firefox and WebKit each run 690 fixture checks.

After [building the adapters](#run-locally) and installing Playwright browsers,
run the focused checks from the repository root.

```sh
python conformance.py --suite golden --extended --strict --export
node runners/browser.mjs --golden
```

The default and unfiltered `--suite mcbor` runs include the same fixtures
and compare fresh signatures across the selected provider matrix.

## Independent document verdicts

[Verification cases](verification_suite.py) compare 12 fields of each native
XMLDSig and COSE result against explicit expectations. DCC.NET and DCC.TS
each issue 21 XML and 22 COSE cases using ephemeral P-256 keys. The other
implementation adds a second signature for the co-signature cases. Both
readers check all 86 cases, giving 2,064 comparisons. Chromium, Firefox and
WebKit replay the same cases from `results/verification.json`.

| Evidence | Assertion |
| --- | --- |
| `integrity`, `signers` | All signatures must verify. Distinguish invalid, unavailable and unsigned. Check signer order and the matching trusted-key index. |
| `keyTrust`, `authenticated` | An embedded key alone cannot authenticate a signer. Empty or incorrect trust lists must never fall back to embedded keys. |
| `policyStatus` | A failed PQ or hybrid requirement retains the evidence for valid classical signatures. |
| `schema`, `schematron`, `rules`, `warnings` | Check PTB XSD separately from the Vanaheimr profile. A negative relative uncertainty fails `REL-SIGN`. A `REL-RATIO` warning permits acceptance. |
| `domainValidity` | Requires both XSD and Schematron for success. XSD failure is decisive. Skipping either check cannot produce a positive verdict. |
| `allValid`, `accepted` | The compatibility result covers requested checks. Strict acceptance additionally requires trusted authentication and full domain validation. |

An authentic COSE payload can fail XSD. A well-formed DCC can have an
invalid signature or incorrect external AAD. Tests also combine independent
failures. The verdict applies to the document. Assessing the instrument
against tolerances still requires a separate [decision rule](#conformity-statements-in-complete-certificates).
Key trust comes from caller-provisioned keys. No certificate path is built.

Both CI and Nightly include these checks. To run just this group after building

```sh
python conformance.py --suite verification --strict --export
node runners/browser.mjs --verification
```

## Resource limits

The [resource suite](resource_suite.py) runs 260 cases in CI and Nightly.
Both libraries issue XMLDSig and COSE documents. Each reader consumes the
same inputs in .NET, Node, Chromium, Firefox and WebKit. Python measures
XML with Expat and walks the original CBOR bytes, counting tags and map
keys. A budget equal to the measured cost must succeed. One unit less
must produce the expected resource error. The extra unit checks that
looser limits still accept the same document.

| Operation | Shared defaults |
| --- | --- |
| XML | 16,777,216 UTF-16 code units, root depth 1 through 128, 250,000 elements, 128 attributes per element including namespace declarations |
| mCBOR-DCC and COSE | 32 MiB input, depth 64 starting at zero, 1,000,000 items per decoded object, 16 MiB per string, 1,000,000 array entries or map pairs subject to the total item budget |
| XMLDSig and COSE | 32 signatures per list, 256 candidate key attempts per verification |
| Metrology | 64 matrix dimensions, 4,096 characters per exact numeric token, 1,000,000 observations or trials, 2,000,000 scalar values |

The tests distinguish source length from UTF-8 byte length, count CBOR
objects inside protected headers and attached payloads separately, and
apply XML limits to embedded signatures. Inspecting a COSE payload checks
its resource use without authenticating it. Signature verification must
report incomplete work and cannot grant trust after exhausting its budget.

The simulation cases also compare actual model calls. Adaptive propagation
reserves the maximum number of batches. A vector model may run once to
determine its width. Global risk calculations count both members of each
pair. These are local implementation budgets. PTB schema validity and
wall-clock execution time are separate concerns.

Run just this group after building the adapters

```sh
python conformance.py --suite resources --strict --export
node runners/browser.mjs --resources
```

The requests, expected error categories and call counts are in
`results/resources.json`. The two native runners contribute 520 checks
to `results/report.json`. Each browser reports its case count in
`results/browser.json` under `resources`.

## XML signatures

[Signature tests](signatures.py) exchange signed certificates in both directions.
[DCC.NET](runners/net/SignatureTests.cs) uses its XMLDSig API for ECDSA,
Ed25519, Ed448, all six RSA profiles, ML-DSA, HashML-DSA, SLH-DSA and
HashSLH-DSA. `DCC.Portable` supplies EdDSA keys. DCC.NET signs and verifies
both components of dual signatures, including EdDSA with ML-DSA.
[DCC.TS](runners/dcc-signatures.mjs) exercises the public XMLDSig API and
the optional `@vanaheimr/dcc/crypto` entry point. The separate
[DCC.TS+Node adapter](runners/signatures.mts) uses the DCC.TS certificate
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
| Post-quantum | HashML-DSA-44, -65 and -87 with SHA-512 in CI and Nightly | SHA-512 |
| Classical | RSA-3072 with PKCS#1 v1.5 or PSS | SHA-256 in CI, also SHA-384 and SHA-512 in Nightly |
| Post-quantum | SLH-DSA SHA2-128f in CI, all twelve SHA2 and SHAKE variants in Nightly | SHA-512 |
| Post-quantum | HashSLH-DSA SHA2-128f with SHA-256 in CI, all twelve RFC 9909 profiles in Nightly | SHA-512 |

CI runs fifteen single profiles, dual P-256 with ML-DSA-65 in both signing
orders (`p256+ml-dsa-65` and `ml-dsa-65+p256`), four raw XML signing variants
(`prefix-default`, `prefix-aliases`, XML comments in values, and pretty-printed
XML) and four [atomic composites](#atomic-composite-ml-dsa).
DCC.NET, DCC.TS and DCC.TS+Node each sign and verify every selected RSA
profile, giving nine intact XML paths per profile. DCC.NET reads both
`RSAKeyValue` and `DEREncodedKeyValue`. For embedded-key checks across all
three readers, the suite also encodes the .NET public key as SPKI in
`DEREncodedKeyValue`. The original signed XML is used for trusted-key checks.

Nightly runs **35 dual-hybrid profiles** in XMLDSig and mCBOR-DCC.
Each of the eleven classical profiles signs alongside ML-DSA-44, -65 and -87.
Two additional profiles start with ML-DSA (`ml-dsa-65+p256` and `ml-dsa-87+ed448`).

| Classical signature | Hash or curve | Pairs with ML-DSA |
| --- | --- | ---: |
| ECDSA | P-256, P-384, P-521 | 9 |
| EdDSA | Ed25519, Ed448 | 6 |
| RSA-3072 PKCS#1 v1.5 | SHA-256, SHA-384, SHA-512 | 9 |
| RSA-3072 PSS | SHA-256, SHA-384, SHA-512 | 9 |

For each pair the three XML writers produce one document each, plus six
documents signed by ordered pairs of different writers. Three readers check
all nine outputs for 27 paths per pair. For `COSE_Sign`, DCC.NET and DCC.TS
each verify four outputs, including both directions of cross-signing.
The 18 RSA pairs therefore add 486 intact XML paths and 144 intact COSE
paths. Both suites also replace each trusted key independently and require
verification to fail when only one key matches.

Replay a single RSA pair with `python conformance.py --suite signatures --profile rsa-sha256+ml-dsa-44`
or `python conformance.py --suite mcbor --profile sha512-rsa-MGF1+ml-dsa-87`.

The EdDSA methods use the pure [RFC 9231 identifiers](https://www.rfc-editor.org/rfc/rfc9231.html#section-2.3.12).
EdDSA signs canonical `SignedInfo` directly. The reference digest applies
to the XML payload. [RSA-PSS](https://www.rfc-editor.org/rfc/rfc9231.html#section-2.3.10)
uses the fixed MGF1 identifiers with the same hash and a digest-length salt.
The suite checks the signature and digest URIs and decoded signature sizes,
including 384 bytes for RSA-3072.

The dual hybrid fixture uses
XPath Filter 2.0 with `subtract /*/ds:Signature`. The Node adapter checks the
fixture's exact `SignedInfo` structure. These tests cover the selected
interop profile and imply no PTB endorsement of the algorithms.

Each verifier receives independent public-key inputs and checks the original
XML without reformatting it. Cases cover wrong keys, changed measurement
values and decimal scale, corrupted signature bytes, missing hybrid components,
XML Signature Wrapping (`<ds:Object>` payload wrapping and duplicate
`<ds:Signature>` injection), embedded `<dsig11:DEREncodedKeyValue>` verification
and tampered `<KeyInfo>`, and policies requiring post-quantum or hybrid
protection. Keys are ephemeral.
`--export` writes signed documents and public SPKI values under
`results/signatures/`. The suite does not establish X.509 chain trust.

### Private key exchange between DCC.NET and DCC.TS

The signature suite exchanges fresh, encrypted PKCS#8 PEM keys in **both
directions** between DCC.TS running in Node.js and each selected DCC.NET
provider. The importer signs a DCC and the exporter verifies the XML against
the original public key. Both sides must produce identical public SPKI.
The runners compare plaintext PKCS#8 DER through HMAC-SHA256 tags with an
independent, random comparison key per exported key. The only permitted
encoding difference applies to the private RSA exponent on Windows.

| Family | CI profiles | Nightly profiles | Private key payload |
| --- | ---: | ---: | --- |
| ECDSA | 3 | 3 | ECPrivateKey for P-256, P-384 or P-521 |
| EdDSA | 2 | 2 | Ed25519 or Ed448 seed in an OCTET STRING |
| RSA-3072 | 2 | 6 | PKCS#1 RSAPrivateKey, PKCS#1 v1.5 or PSS signatures |
| ML-DSA | 3 | 3 | 32-byte seed tagged `[0]` for ML-DSA-44, -65 or -87 |
| SLH-DSA | 1 | 12 | 64, 96 or 128 bytes |
| HashSLH-DSA | 1 | 12 | 64, 96 or 128 bytes |
| HashML-DSA | 3 | 3 | 32-byte seed tagged `[0]` |
| Composite ML-DSA | 4 | 18 | 32-byte ML-DSA seed followed by the traditional private key |

With platform ML-DSA available, CI checks 38 directed exchanges for 19
profiles. Nightly covers 59 profiles, including both .NET providers where
available. See `privateKeyPaths` for the expected and completed exchanges
per profile. Replay one with `python conformance.py --profile ml-dsa-65`
or `python conformance.py --extended --profile sha384-rsa-MGF1`.

The exporter requires `RequireAllPresentValid` for classical signatures,
`RequirePostQuantum` for pure and prehashed PQ signatures and `RequireHybrid`
for atomic composites. The suite also requires both importers to reject
wrong passwords for classical and pure ML-DSA keys, and mismatched curves
or parameter sets for ECDSA, EdDSA and pure ML-DSA. RSA keys can be used
with different hashes and paddings. Dual signatures reuse the standalone
key formats.

- ECDSA, EdDSA, all six RSA profiles and pure ML-DSA use the DCC.NET XML API. For ECDSA,
  the runner encrypts the DER from `ExportPkcs8PrivateKey()` with
  `Pkcs8PrivateKeyInfo.Encrypt`. The direct Windows CNG encrypted export
  adds a KeyUsage attribute and repeats the curve inside ECPrivateKey.
  The pinned DCC.TS importer rejects that encoding.
- For Ed25519 and Ed448, the runner uses `DCCPortableEdDsa` for RFC 8410
  key material and `Pkcs8PrivateKeyInfo` for encrypted PEM transport.

On Windows, [CNG can export a different representation of the RSA private exponent](https://learn.microsoft.com/en-us/windows/win32/api/bcrypt/ns-bcrypt-bcrypt_rsakey_blob#remarks).
For standalone and composite RSA keys imported from DCC.TS, the runner
checks the original PKCS#8 input tag, the algorithm identifier, every
other PKCS#1 field and the ML-DSA seed when present. The entire RSA encoding
must match an independent export by the Windows RSA provider. The report
records these cases as `rsa-exponent-normalized`. Public key equality and
successful signature verification remain mandatory.

The harness passes encrypted keys, random Unicode passwords and comparison
data through local process pipes. Reports and `--export` artifacts omit them.
The test uses PBES2 with AES-256-CBC and PBKDF2-HMAC-SHA256. Its low iteration
count (1,000) is for ephemeral test keys only.

### HashML-DSA

The three prehash profiles use the [NIST CSOR identifiers](https://csrc.nist.gov/projects/computer-security-objects-register/algorithm-registration)
for signatures and public keys. The DCC.NET/DCC.TS XML binding represents
the OID as a `urn:oid:` SignatureMethod. HashML-DSA signs canonical SignedInfo
with SHA-512 and an empty context. The XML reference digest is computed separately.

| Profile | OID suffix under `2.16.840.1.101.3.4.3` | Raw public key (bytes) | Signature (bytes) |
| --- | ---: | ---: | ---: |
| `hash-ml-dsa-44-with-sha512` | 32 | 1312 | 2420 |
| `hash-ml-dsa-65-with-sha512` | 33 | 1952 | 3309 |
| `hash-ml-dsa-87-with-sha512` | 34 | 2592 | 4627 |

CI exchanges all three profiles between DCC.TS and DCC.NET (12 paths).
Nightly runs both `dotnet` and `portable` where available (27 paths).
The portable provider uses Bouncy Castle. The independent `node:crypto`
adapter does not implement HashML-DSA. See `hashMlProviders` in the report.

Each reader checks [three public test vectors](vectors/hash-ml-dsa.json)
from [NIST ACVP sigGen](https://github.com/usnistgov/ACVP-Server/tree/c719d09ba78c58c8a2083f0967c23fafb2e088bc/gen-val/json-files/ML-DSA-sigGen-FIPS204)
with and without the required context. XML mutations include a pure ML-DSA
key identifier and a different HashML-DSA parameter set. Public keys are exchanged
as standalone DER SubjectPublicKeyInfo with absent parameters. PKIX use is
excluded by [RFC 9881 §8.3](https://www.rfc-editor.org/rfc/rfc9881.html#section-8.3).
Replay a single profile with
`python conformance.py --extended --profile hash-ml-dsa-65-with-sha512`.

### SLH-DSA providers

CI checks SHA2-128f with the platform provider when available and
[DCC.NET-Portable](libs/DCC.NET/DCC.Portable/DCCSlhDsaKey.cs) otherwise.
Nightly runs Bouncy Castle for all twelve pure SLH-DSA profiles and adds
the .NET platform provider wherever supported. Each writer exchanges the
original XML and SPKI with every reader, including DCC.TS and DCC.TS+Node.
Tests cover trusted keys, embedded keys, changed measurements, incorrect
keys, corrupted signatures and the post-quantum and hybrid policies.

| Nightly .NET providers | Writers × readers per profile | Paths across 12 profiles |
| --- | ---: | ---: |
| `portable` | 3 × 3 | 108 |
| `dotnet` and `portable` | 4 × 4 | 192 |

The report records the selected providers under `slhProviders`. Replay a
single profile with `python conformance.py --extended --profile slh-dsa-shake-256s`.

### HashSLH-DSA

The XML profile uses the [RFC 9909](https://www.rfc-editor.org/rfc/rfc9909.html)
algorithm identifier as a `urn:oid:` SignatureMethod. This is a DCC.NET/DCC.TS
interoperability convention. The SPKI carries the same OID with absent parameters.
The SHA-512 XML reference digest is separate from the prehash of canonical
`SignedInfo`. XML signing uses an empty FIPS 205 context.

| Parameter sets (s and f) | Prehash | OID suffix under `2.16.840.1.101.3.4.3` |
| --- | --- | --- |
| SHA2-128 | SHA-256 | 35–36 |
| SHA2-192 and SHA2-256 | SHA-512 | 37–40 |
| SHAKE-128 | SHAKE128, 32 bytes | 41–42 |
| SHAKE-192 and SHAKE-256 | SHAKE256, 64 bytes | 43–46 |

CI and Nightly verify [twelve public NIST vectors](vectors/hash-slh-dsa.json)
with the supplied context and reject each signature when the context is omitted.
The file retains the source revision, group and case IDs from
[ACVP sigGen](https://github.com/usnistgov/ACVP-Server/tree/c719d09ba78c58c8a2083f0967c23fafb2e088bc/gen-val/json-files/SLH-DSA-sigGen-FIPS205).
Binary fields are Base64. No private keys are included.

Nightly exchanges XML between DCC.TS and DCC.NET Portable (48 intact paths)
and includes the .NET platform provider where available (108 intact paths).
The report lists these providers under `hashSlhProviders`.
The independent `node:crypto` adapter only participates in pure SLH-DSA.
Mutations include a pure SLH-DSA OID in the embedded key and a changed
SignatureMethod. Replay one profile with
`python conformance.py --extended --profile hash-slh-dsa-shake-128f-with-shake128`.

### Browser interoperability

Both Ubuntu and Windows CI jobs run [Playwright](runners/browser.mjs) in Chromium,
Firefox and WebKit. Each engine verifies all 18 RFC and 15 NIST reference vectors,
runs XSD validation and XML parse/serialize round-trips (cross-checked by
DCC.NET), converts all 13 scalar readings to SI base units, encodes and decodes
Metrological CBOR Tag 44252 against golden vectors, verifies byte-for-byte
`mCBOR-DCC (v1)` wire identity against DCC.NET, exchanges `COSE_Sign` (Tag `98`)
multi-signatures (classical, dual-hybrid, and atomic composite ML-DSA), bridges
DCC.NET XMLDSig-signed XML through browser `COSE_Sign` `mCBOR-DCC` back to
reconstructed XML verified by DCC.NET, reads signed XML documents from
.NET or the Node adapter and signs fresh XML.
The browser rejects wrong keys and changed measurements. The selected
peers verify the browser output. Nightly exchanges all 18 RSA/ML-DSA dual
profiles with each browser in both XMLDSig and `COSE_Sign`.
Each browser signs and verifies all three
HashML-DSA variants in CI and Nightly. Each browser verifies all twelve HashSLH-DSA
XML profiles in Nightly. Browser key generation and signing sample the 128f
variants of pure SLH-DSA and HashSLH-DSA and include every other selected profile.
The engine versions, successful exchanges and any per-engine errors are
recorded in `results/browser.json`.

### Browser package matrix

[Isolated consumers](browser_packages.py) complement the full source-based
exchange above. Each row runs in Chromium, Firefox and WebKit twice, once
importing only `@vanaheimr/dcc` and once adding `@vanaheimr/dcc/crypto`.

| Consumer | Source | When |
| --- | --- | --- |
| `checkout` | Built DCC.TS checkout and its installed dependencies | CI and Nightly |
| `packed` | Fresh `npm pack` tarball installed in an empty consumer, checked against the pack integrity | CI and Nightly |
| `release` | [Registry lockfile](runners/npm-release/package-lock.json) with DCC 0.6.0, COSE 0.21.0, Metrological CBOR 0.16.0 and PTB dcc-js 2.0.0-rc.4 | CI and Nightly |
| `latest` | Fresh resolution of `@vanaheimr/dcc@latest` and its runtime dependencies | Nightly |

The package installations disable lifecycle scripts. The [runner](runners/browser-packages.mts)
checks the esbuild input graph for dependencies outside each consumer and
checks that the optional entry appears only in the crypto bundle. Each page
loads an ES module in a fresh HTTPS context. External requests and Node
globals fail the checks. The core still provides signature APIs that take
keys supplied by callers.

[Browser checks](runners/package-checks.mts) cover the 111 frozen documents,
D-SI decimal scale, prohibited DTDs, schema versions, 35 uncertainty cases
and the generated certificates below. The pinned release also round-trips
three readings through the published PTB package. Crypto pages verify all
five frozen COSE messages, check all 12 XMLDSig verdicts, reject mutations and reproduce Ed25519 XMLDSig
and COSE bytes. They create fresh XML and COSE signatures using WebCrypto
P-256, ML-DSA-65, their dual combination and the atomic composite profile.
DCC.NET verifies all eight outputs per crypto page. Generated private keys
stay in the browser.

All consumers, including the published packages, face the same requirements
without exceptions. Any mismatch fails the run. A later preservation fix in
DCC.TS can therefore require a new release before the `release` and `latest`
rows pass again. See `results/browser-packages.json` for
package versions and integrity, bundle sizes and hashes, per-group check
counts and failures. The 18 CI configurations and 24 Nightly
configurations are counted separately from `results/report.json`.

After building and installing the Playwright engines, run the focused matrix
from the repository root with

```sh
python conformance.py --suite golden --strict --export
python conformance.py --suite uncertainty --strict --export
python conformance.py --suite generated --strict --export
python browser_packages.py
python browser_packages.py --latest
```

### Atomic Composite ML-DSA

The [composite suite](composite.py) checks one XMLDSig `Signature`, one
`SignatureValue` and one DER SubjectPublicKeyInfo containing both public
keys. Each signer uses the DCC.NET algorithm URI and SHA-512 XML reference
digest. The composite message encoding, pre-hash and component algorithms
follow [RFC 10073](https://www.rfc-editor.org/rfc/rfc10073.html).
The XML binding is specific to this interoperability profile.

| ML-DSA | CI XML profiles | Additional Nightly XML profiles |
| --- | --- | --- |
| 44 | ECDSA P-256 | RSA-2048 PSS and PKCS#1 v1.5, Ed25519 |
| 65 | ECDSA P-256 and P-384 | RSA-3072 and RSA-4096 with both paddings, Brainpool P256r1, Ed25519 |
| 87 | ECDSA P-384 | ECDSA P-521, Brainpool P384r1, Ed448, RSA-3072 and RSA-4096 PSS |

CI pairs DCC.TS and [DCC.TS+Node](runners/composite.mts) with one available .NET
provider per profile for 36 paths. Nightly (`--extended`) runs every available writer
against every available reader, including self-verification. Each reader
checks hybrid and post-quantum policies, changed measurements, wrong keys
and corrupt or missing signature components.

| Nightly participants per profile | Intact XML paths |
| --- | ---: |
| DCC.TS, DCC.TS+Node and DCC.NET-Portable (no platform ML-DSA) | 9 |
| Those three plus DCC.NET-Adapter | 16 |
| All four plus DCC.NET with built-in CompositeMLDsa | 25 |

The report lists the selected .NET providers in `compositeProviders` as an
array per XML profile.

- `dotnet` uses [DCC.NET](runners/net/CompositeFixtures.cs) with the built-in
  `CompositeMLDsa` API and checks trusted and embedded keys. CI prefers this
  provider whenever `CompositeMLDsa.IsAlgorithmSupported` is true.
- `portable` uses [DCC.NET-Portable](libs/DCC.NET/DCC.Portable) with Bouncy Castle
  ML-DSA through the same DCC.NET XML signing and verification API. Nightly
  requires this provider on all 18 profiles, including embedded key checks.
- `adapter` uses the [independent test implementation](runners/net/PortableComposite.cs)
  with .NET ML-DSA and RSA and Bouncy Castle for EC, EdDSA and SHAKE.
  Nightly runs it on all 18 profiles, including those supported by `dotnet`.

Provider selection precedes signing. Failures never trigger a fallback.
With .NET ML-DSA available, Nightly expects 288 paths plus nine per profile
supported by `dotnet`. Four supported profiles give 324 paths and 13 give 405.

Before signing, each DCC.NET composite writer exports and imports its
ephemeral private key in RFC 10073 raw format, then returns it to the
original provider through encrypted PKCS#8. The intermediate provider is
the other DCC.NET implementation where available. Each
`private-key-roundtrip` check compares the algorithm and public SPKI.
Readers verify the resulting XML against the original public key.
DCC.TS also signs with an encrypted PKCS#8 reimport after comparing SPKIs.

The separate [private key exchange](#private-key-exchange-between-dccnet-and-dccts)
tests transfer encrypted keys between DCC.TS and DCC.NET in both directions.
The exporter requires `RequireHybrid` when verifying the signed XML.
CI checks eight exchanges for the four core profiles. Nightly checks 36
with `portable` plus two per supported `dotnet` profile, giving 44 with
four platform profiles and 62 with thirteen. The independent adapters
only participate in public-key and signature tests. Run all 18 profiles
with `python conformance.py --suite composite --extended`.

Both CI and Nightly also verify **all 18** [public reference cases](vectors/rfc10073.json)
from [RFC 10073 Appendix E](https://www.rfc-editor.org/rfc/rfc10073.html#appendix-E)
with empty, supplied and mismatched contexts. The data contains only the
message, context, public keys and signatures. The [registry](runners/composite.json)
maps each XML algorithm suffix to the final arc of its OID under
`1.3.6.1.5.5.7.6` and the case-sensitive label following `COMPSIG-`.

## Lossless mCBOR-DCC (v1) and COSE_Sign multi-signatures

The [mCBOR-DCC suite](mcbor_suite.py) verifies the deterministic binary
representation specified in [MCBOR-DCC.md](MCBOR-DCC.md) (`#6.55799(DccRootMap)`,
media type `application/vnd.ptb.dcc+cbor`) across DCC.NET and DCC.TS:

- **Wire identity and round trips for the tested corpus.** Every schema-valid XML
  vector and Good-Practice certificate (Eichrecht DC-HPC charger, three-phase AC
  power & impedance, OIML E1 mass standards, DKD-R 6-1 deadweight pressure
  balance, ITS-90 SPRT temperature) is encoded by both DCC.NET and DCC.TS using
  RFC 8949 §4.2.1 deterministic CBOR with descriptive `camelCase` text keys and
  direct CBOR Tag `44252` (`MetrologicalValue`) scalar readings. Both encoders
  must produce **identical bytes**, and each decoder reconstructs XSD-valid
  Canonical DCC-XML matching the full domain model and semantic XML content.
- **Native RFC 9052 `COSE_Sign` (CBOR Tag `98`) multi-signatures across all 94 profiles:**
  Exchanges 1..N binary signatures across classical (ECDSA, RSA PKCS#1 v1.5 & PSS,
  native Ed25519/Ed448), pure and prehashed ML-DSA (`HashML-DSA`), pure and
  prehashed SLH-DSA (`HashSLH-DSA`), all 35 parallel dual-hybrids (including
  cross-process co-signing `DCC.NET -> DCC.TS` and `DCC.TS -> DCC.NET`), and
  all 18 RFC 10073 Atomic Composite ML-DSA profiles. Security mutations verify
  rejection of wrong keys, tampered embedded SPKI, 1-ULP Tag `44252` payload edits,
  altered Tag `44252` decimal scale (`800.00` vs `800.000`), stripped hybrid
  co-signature components, `alg`-header downgrade to `unprotected`, corrupted
  signature bytes, non-minimal CBOR tags/integers, unsorted or duplicate CBOR map
  keys, trailing bytes, and indefinite-length CBOR arrays.
- **`COSE_Sign` interoperability with [COSE.NET](libs/COSE.NET) (`CoseNetInteropTests.cs`) and [@vanaheimr/cose](runners/cose-ts-cli.mjs):**
  Exchanges RFC 9052 `COSE_Sign` envelopes in all directions between `COSE.NET`
  (`COSESign`), `@vanaheimr/cose` (`CoseSign`), `DCC.NET`, and `DCC.TS` across
  ECDSA (`-7/-35/-36`), EdDSA (`-8`), RSA (`-257..-259`, `-37..-39`), pure
  ML-DSA (`-48..-50`), dual multi-signatures (`ES256 + ML-DSA-65`), and
  provisional `-58` (`ML-DSA-44-Ed25519`, including direct `COSE.NET <-> @vanaheimr/cose`
  cross-verification).
- **RFC 9360 X.509 `x5chain` (COSE header label `33`) interoperability & security checks:**
  Exchanges protected single-certificate (`33: bstr`) and leaf-first chain (`33: [+ bstr]`)
  `COSE_Sign` envelopes — both `x5chain`-only (`includeSpki: false`) and
  combined `x5chain + "spki"` — across `DCC.NET`, `DCC.TS` in Node, and Chromium,
  Firefox, and WebKit browsers (`DCCMcborSignature.Verify(bytes, trustedCert)` /
  `DCCKey.fromTrustedCertificate` as well as embedded `x5chain` verification and
  X.509 subject extraction). An independent CBOR check compares the ordered
  DER bytes with the certificates supplied to the writer. Tests also
  exchange protected `x5t` thumbprints (label `34`) with an inline chain in both
  directions, reject an altered leaf that keeps its public key and distinguish
  embedded integrity from authentication. Negative mutations verify rejection of changed issuers,
  duplicate certificate headers, wrong trusted
  certificates, mismatched `33: x5chain` leaf keys vs `"spki"` headers, malformed
  DER or empty arrays in `x5chain`, and `33: x5chain` attached to `HashML-DSA`
  signatures ([RFC 9881 §8.3](https://www.rfc-editor.org/rfc/rfc9881.html#section-8.3)).
- **Zero-duplication XMLDSig preservation (`XML -> mCBOR -> XML`):** Certificates
  signed in the Canonical DCC-XML Profile transport their verbatim `<Signature>`
  elements in `"xmlSignatures"` without duplicating XML payload bytes, can be
  additionally `COSE_Sign`-signed in binary transport, and reconstruct back into
  Standard XML whose original W3C XMLDSig signatures validate in both DCC.NET
  and DCC.TS (while corrupted inner XMLDSig blocks are still rejected even under
  a valid outer `COSE_Sign`). Non-canonical pretty-printed signed XML is rejected
  by default unless `stripNonCanonicalXmlSignatures` is explicitly requested.
- **Wire-size & throughput benchmarks:** Across the shared vector and the five
  Good-Practice certificates, unsigned `mCBOR-DCC` reduces certificate size by
  **61 % – 71 %** compared to formatted DCC-XML (**36 % – 53 %** vs minified
  Canonical XML), cuts P-256 signature framing overhead by **5.1×** (`212 B` vs
  `1,091 B`), and speeds up validated decoding by **~2.5×** (see
  [MCBOR-DCC.md §7](MCBOR-DCC.md#7-wire-size--throughput-comparison-dcc-xml-vs-mcbor-dcc-v1)).

Run the binary suite alone with `python conformance.py --suite mcbor --export`
or `python conformance.py --suite mcbor --extended`.

## Schematron for DCC 3.4.0-rc.4

CI and Nightly validate the same [608 documents](vectors/schematron.py)
against the pinned DCC and D-SI schemas, then evaluate two Schematron
profiles with SaxonC. The [inventory](schematron/INVENTORY.md) maps every
upstream assertion and report to the corresponding local rule.

| Profile | Checks | IDs producing findings on these inputs |
| --- | ---: | ---: |
| [Unmodified PTB dcclib](libs/dcclib/src/dcclib/validation/schema/dcc.sch) | 59 | 54 |
| [Vanaheimr DCC 3.4.0-rc.4](schematron/dcc-3.4.0-rc.4.sch) | 98 | 97 |

The local profile is an independent project specification. It covers shared,
local and nested measurement context, references, translations, country and
language codes, dates, releases, units, uncertainty lists and token spacing.
Five upstream checks select elements absent from the rc.4 vocabulary. A
separate unit test exercises the local version guard with a missing attribute
because the XSD already rejects that input.

The [runner](schematron_suite.py) checks the exact IDs, severities and number
of occurrences for each document and profile, including informational reports
and the upstream warning about expecting 3.3.0. A negative case passes when
it produces precisely the specified findings. For example, `ref-mixed` uses
`refId="meter unknown"`. The PTB rule accepts one resolved ID. The local rule
reports `REF-UNKNOWN` on the attribute.

### Metrological rules

The [350 metrology cases](vectors/schematron_metrology.py) exercise 35
[additional project rules](schematron/INVENTORY.md#metrological-rules).
They cover interval endpoints and coverage, uncertainty contributions,
correlations, real and complex series, covariance matrices and alternative
representations of a quantity. The validators compare finite decimal values
exactly, including scientific notation. They skip numerical comparisons
with unknown values such as `NaN`.

For example, `hybrid-si` combines 800 V with 8,000 mV. The latter is 8 V.
`HYBRID-VALUE` warns about the discrepancy because rounding can also cause
unequal values. The vectors include exact matches for all 24 SI prefixes.

### Positive semidefiniteness of covariance matrices

The 84 dedicated cases cover ordinary and compact matrices, split columns,
mixed units, rank loss and exact decimal boundaries. For example, a 3 × 3
matrix with ones on the diagonal and −0.5 everywhere else is singular and
positive semidefinite. Changing each off-diagonal entry to
−0.5000000000000000000000000001 breaks positive semidefiniteness while all
pairwise bounds still hold. The profile reports `COV-PSD` for the latter.

SaxonC, DCC.NET and DCC.TS use fraction-free elimination. A separate
[Python test](tests/test_schematron.py) verifies the numeric expectations
by enumerating every principal minor with rational arithmetic through 8 × 8.
The [profile inventory](schematron/INVENTORY.md#covariance-matrices) explains
when the verdict is indeterminate and produces `COV-PSD-UNKNOWN`.

### Native validation and exchange

[DCC.NET](libs/DCC.NET/DCC/Schemas/DCCSchematron.cs) and
[DCC.TS](libs/DCC.TS/src/schemas/schematron.ts) implement the fixed Vanaheimr
profile offline. The suite compares both libraries' embedded sources with
the reviewed `.sch` file. SaxonC independently evaluates that file. For
every case the native result must agree on validity and every occurrence
of each rule ID, role, namespace-qualified XPath and message. Diagnostic
order is immaterial. XSD validity and the semantic verdict stay separate.

| Input | .NET and Node | Chromium, Firefox and WebKit, each |
| --- | ---: | ---: |
| 608 XML documents | 2,432 | 1,824 |
| 139 typed certificate exchanges | 556 | 417 |
| 7 invalid interval models in .NET | 7 | — |
| TypeScript parser rejection on both original and .NET output | 14 | 14 |
| **Total checks** | **3,009** | **2,255** |

Both libraries validate each original and each other's serialized XML.
For raw XML, canonical comparison also checks that the exchange preserves
content, including whitespace inside lists. The typed cases cover measurement
context at shared, result, nested list and quantity level. They call
`ValidateSchematron()` and `validateSchematron()` on parsed certificates.
SaxonC rechecks their serialized models because a model can normalize XML.
Each browser validates the originals and the .NET exports, then sends its
own serialization back to .NET.

Seven additional typed inputs have reversed bounds or exclude an equal
endpoint. DCC.NET can represent them and reports the error via Schematron.
DCC.TS rejects them with `ERR_DSI_QUANTITY_INVALID` before serialization.
The suite checks these rejections separately. Both directions of the raw
XML exchange still run for all seven.

After building the adapters and installing the Playwright engines, run

```sh
python conformance.py --suite schematron --strict --export
node runners/browser.mjs --schematron
python conformance.py --suite schematron --case met-psd-1-positive-determinant --strict --export
node runners/browser.mjs --schematron
```

Each export replaces `results/schematron/` with the selected XML inputs
and .NET exchanges. The browser runner writes `results/browser.json`.
In `results/report.json`, `schematron.cases` contains expected findings and
actual SVRL diagnostics with locations and messages. The `interop` field
reports passed and expected comparisons by exchange path. The `counts` and
`ruleCounts` fields show occurrences and profile sizes. The comparison
`differencesBeyondVersion` lists documents with differing ID or severity
counts after excluding the version check from this statistic alone.
With the reviewed PTB revision, 293 documents differ. Under the local
profile, 274 have only informational findings, 71 have warnings without
errors and 255 have at least one expected error. The `metrology` field
tracks case and rule coverage and expected interval rejections.

## Metrology

Both implementations convert scalar readings to volts, amperes and watts
and must reject incompatible dimensions. Decimal expectations cover SI
prefixes and precision boundaries.

### First-order GUM propagation for correlated inputs

The [GUM vectors](vectors/gum.py) exercise the public `DCCGum` APIs using
D-SI covariance matrices or standard uncertainties and correlation matrices.
The original propagation set contains 34 CI cases per library, including
17 expected rejections. Nightly runs
60 cases with additional full-rank and singular Gram matrices up to 10 × 10.
The Python reference uses exact fractions to sum diagonal and pair terms
and evaluates square roots with 180 decimal digits. The suite compares
all variances and cross-covariances exactly and allows rounding of roots
at the precision of the common decimal range.

The signed sensitivities are supplied at the operating point. Cases cover
power and resistance derived from a shared voltage and current, SI prefix
changes, perfect and near-perfect correlations, cancellation down to
10⁻²⁸, zero uncertainties, incompatible units and invalid matrices.
The model is linearized. It does not infer a distribution or confidence
level from a coverage factor.

For 7 CI and 33 Nightly propagation matrices the suite exchanges structured D-SI XML
and compact XML lists in both directions. Each receiver gets the matrix
only through XML, together with the Jacobian and coverage factor. The XSD
check embeds the local compact type in a multivariate uncertainty region.
Chromium, Firefox and WebKit import .NET matrices and send their own XML
back to .NET. The report counts direct vectors and browser exchanges separately
from calibration tests.

### Effective degrees of freedom and uncertainty budgets

[Phases 13 and 14](vectors/gum_budget.py) add 39 CI and 53 Nightly cases
to the first-order suite (73 and 113 GUM cases in total). Both libraries,
Node and all three browsers evaluate the same signed sensitivity rows.
Eleven additional matrices cross the .NET/TypeScript boundary in both
structured and compact D-SI XML. The row, degrees and probability are
separate model parameters. No private budget vocabulary is added to DCC.

- For each input, the budget gives the signed standard contribution and
  diagonal variance. Each nonzero pair reports covariance, correlation
  and the full signed cross term. The allocation assigns half the cross
  term to each input. A negative share or a share above one is possible.
  Fractions are undefined at exact cancellation.
- The [JCGM 100 G.6.4](https://www.bipm.org/documents/20126/2071204/JCGM_100_2008_E.pdf)
  calculation uses the exact rational Welch–Satterthwaite estimate
  `νeff = uc⁴ / Σ((ci ui)⁴ / νi)`. The Student-t factor uses the lower
  integer degree even when the displayed estimate rounds up. All-known
  contributions use the normal limit. The automatic calculation rejects
  zero variance and active correlations with estimated variances. Fixed
  factors remain available for those budgets.
- The Python oracle computes allocations as `ci (U c)i` with rational
  arithmetic. The 26 reference quantiles come from high-precision
  incomplete beta inversion and the inverse error function, independently
  of the libraries. The test compares the 16-place factor exactly and
  checks both standard and expanded uncertainty. [Regression tests](tests/test_gum_budget.py)
  cover cancellation, near-integer truncation and signed allocations.

### Monte Carlo propagation under GUM Supplement 1

The [Monte Carlo vectors](vectors/monte_carlo.py) check the scalar method
in [JCGM 101:2008, sections 7.6–7.9](https://www.bipm.org/documents/20126/2071204/JCGM_101_2008_E.pdf#page=38).
CI runs 33 cases per library. Nightly runs 40, including 32,768-trial
simulations and an adaptive 99.5 % interval. Thirteen invalid requests
exercise input and budget validation. Fixed trial counts are test fixtures
and make no general claim about the precision of a measurement.

The Python reference uses a shared deterministic seed, independent decimal
logarithms and square roots, centered residuals and explicit order statistics.
It checks both symmetric and shortest coverage intervals, ties, singular
covariances and the four adaptive stopping statistics. Tests also compare
sample moments with analytical results for a squared rectangular input and
the power of correlated voltage and current inputs.

Both implementations exchange all 128 output values of each of three
seeded simulations as `si:realListXMLList` and the corresponding scalar
results as `si:real` with `si:coverageIntervalMU`. The suite checks the XML
against the D-SI schema and verifies the sample order. The receiver
recomputes the statistics from the sample list without access to the model
or seed and separately reads the interval. Each browser both imports
.NET XML and sends its own exports back to .NET. Including the exchanges,
there are 45 browser checks per engine in CI and 52 in Nightly.

### Validate GUM results with Monte Carlo

The [validation vectors](vectors/validation.py) exercise
[JCGM 101:2008, section 8](https://www.bipm.org/documents/20126/2071204/JCGM_101_2008_E.pdf#page=41)
in DCC.NET, Node and browsers. CI runs 29 cases per library and Nightly
runs 34. Ten requests check rejection of incompatible units and probabilities,
invalid intervals, precision, factors and batch budgets.

The Python reference uses pooled sample statistics to derive the comparison
tolerance δ. It tests the four batch statistics against δ/5 and compares
both endpoint differences with δ, including ties. Cases cover the first
adaptive rows in JCGM 101 tables 2 and 3, a Gaussian input, a squared
uniform input with zero sensitivity at the origin and a controlled shift
between batches. The shift produces endpoint agreement before the simulation
stabilizes. The outcome remains inconclusive until the stricter test passes.

Ten cases transfer pairs of D-SI quantities in both directions. The suite
validates each `si:expandedMU` and `si:coverageIntervalMU` document against
the D-SI schema. The receiving library recomputes the endpoint comparison
using only those two readings and the requested precision. The data do
not establish convergence. Including XML imports and exports, each browser
runs 49 checks in CI and 54 in Nightly.

### Joint Monte Carlo propagation under GUM Supplement 2

The [joint vectors](vectors/joint.py) exercise
[JCGM 102:2011, sections 7.6–7.8](https://www.bipm.org/documents/20126/2071204/JCGM_102_2011_E.pdf#page=36).
CI runs 37 cases per library, including ten invalid requests. Nightly runs
44 with larger simulations and models of up to eight outputs. Each trial
keeps its outputs together. The example in equation (22) uses one common
rectangular input and two independent normal inputs. Its two output
variances are both 2 and the covariance is 1.9.

The independent Python reference orthogonalizes centered columns in
observation space to check the Mahalanobis distances. It also checks
rectangular regions, rank-deficient samples, boundary ties, small
covariances and grid approximations to the smallest coverage region.
Closed regions include the point at rank ceil(pM) and all ties. Three
controlled adaptive runs test stabilization, changing correlation and
changing tail weight with fixed marginal means and variances.

Ten cases exchange both structured `si:realList` and compact
`si:realListXMLList` in both directions. The receiving library reads
the estimates, units, covariance entries with their product units,
region type, probability and common factor from schema-validated XML.
Each browser imports .NET documents and generates its own for .NET to
read. This gives 77 checks per browser in CI and 84 in Nightly.

### Conformity assessment and decision risks

The [conformity vectors](vectors/conformity.py) exercise binary decision rules
from [JCGM 106:2012, sections 7–9 and Annex A.5](https://www.bipm.org/documents/20126/2071204/JCGM_106_2012_E.pdf).
CI runs 63 cases per library and Nightly runs 96, including 16 invalid requests.
Tests cover inclusive one- and two-sided limits, asymmetric acceptance,
guarded acceptance and rejection, existing MPE decisions, measurement
capability, bounds from coverage intervals and empirical distributions.
The diode, pressure vessel, motor oil and resistor examples use the original
inputs with unrounded intermediate values.

The independent Python reference evaluates normal probabilities with a
positive-term series. For process risks it conditions on the measurement and
integrates with Simpson's rule. The libraries condition on the true property
and use Gauss-Legendre quadrature. Comparisons with the numerical process
reference allow an absolute difference of 10⁻¹⁵. Both libraries must agree
at every reported digit. Tests count false acceptances and false rejections
over the entire population and check conservation of probability.

Fourteen cases exchange XSD-validated D-SI quantities and sample lists in each
direction. Each reader receives the specification separately and recomputes
the decision from `si:standardMU`, `si:expandedMU`, `si:coverageIntervalMU`
or the output samples in `si:realListXMLList`. For sample lists the measured
value also travels separately. Each browser runs 91 checks in CI and 124
in Nightly, including imports from .NET and browser exports read by .NET.

### Conformity statements in complete certificates

The [decision vectors](vectors/decisions.py) exercise
[ILAC-G8:09/2019 §4.2](https://sys.global-aci.org/uploads/documents/ILAC_G8_09_2019.pdf#page=9)
and [JCGM 106 §8](https://www.bipm.org/documents/20126/2071204/JCGM_106_2012_E.pdf).
CI runs 35 cases per library and Nightly runs 53. Both exchange complete
certificates between .NET, Node and Chromium, Firefox and WebKit. Each
direction covers 17 certificates in CI and 34 in Nightly, each as canonical
XML and mCBOR-DCC. Writers must agree byte for byte. Each browser runs 103
decision checks in CI and 189 in Nightly.

The Python reference uses signed distances to each tolerance limit. The
binary rule accepts the endpoints. With a positive non-binary guard the
inner edge and tolerance limit are conditional passes and the outer edge
is a conditional failure. A zero guard includes the tolerance endpoint.
Separate DCC policies allow pass/noPass and noFail/fail. The
`DCC-Decision/1` convention and tie choices are local to this profile.

The receiver gets the agreed limits and rule separately. It reads the
measurements and expanded uncertainties from the certificate, recomputes
the decisions and checks `dcc:convention`, the ordered `refId` tokens and
`dcc:conformity` or `dcc:conformityXMLList`. Mutations include swapped
references, changed readings, uncertainties, rule text, list lengths,
status order and incorrect scalar/list selection. Native Schematron
checks also exercise `REF-UNKNOWN` and `SPACE-STATUS` on the original XML.
A schema-valid certificate can contain inconsistent decisions.

### Joint conformity of several properties

The [joint vectors](vectors/joint_conformity.py) extend the specific and
global risk concepts of [JCGM 106](https://www.bipm.org/documents/20126/2071204/JCGM_106_2012_E.pdf)
to a complete vector of properties. See also the
[IUPAC/CITAC guide on multicomponent risks](https://doi.org/10.1515/pac-2019-0906).
The geometry follows the boxes and ellipsoids used for coverage in
[JCGM 102 §7.7](https://www.bipm.org/documents/20126/2071204/JCGM_102_2011_E.pdf#page=36).
Here the parties supply the tolerance and acceptance regions separately.
The profile does not infer a specification from a coverage region.

- Acceptance depends on the measured vector. Conformance probability
  counts complete posterior vectors inside tolerance. Two fixtures have
  identical marginal pass rates of 50% but joint rates of 50% and 0%.
  Probability thresholds use the exact sample counts before rounding.
- Global risks count false acceptance and false rejection over the full
  set of property and measurement pairs. The Gaussian models exercise
  process variation, measurement error, bias and singular covariances.
- The [Python reference tests](tests/test_joint_conformity.py) check
  analytic probability limits and risk accounting. The reference solves
  the ellipsoid equations with rational elimination, including the
  support constraint for singular shapes.

CI checks 51 cases per library and Nightly checks 62, including 16 invalid
inputs and five schema-valid mutations of readings, references, convention
or statuses. Six certificates in CI and nine in Nightly travel each way
as XML and mCBOR-DCC. Each carries individual decisions plus one aggregate
`dcc:conformity` with ordered references. Each reader recomputes the
decisions using the separately agreed rule. The local `DCC-Joint/1`
description records both regions and coordinate units. It is specific to
this profile. Chromium, Firefox and WebKit each run 75 joint checks in
CI and 98 in Nightly, including exchanges with .NET in both directions.

### Calibration curves and permissible errors

The [calibration vectors](vectors/calibration.py) run against the public
`DCCCalibrationCurve` APIs in DCC.NET and DCC.TS. CI runs 60 cases per
library and Nightly runs 144, including a sweep through six segments of a
shuffled table. The reference values come from explicit examples and a
closed-form expression for the chords of a parabola. The suite compares
decimal strings numerically, including 10⁻²⁸ A and integers above 2⁵³.
Only the repeating third and irrational square root cases allow an absolute
difference of 10⁻²⁶ in the reported unit.

Tests cover correction and error signs, prefixes, independent uncertainties
at both calibration inputs and the live reading, mixed coverage factors,
extrapolation with explicit permission, invalid tables and unit mismatches.
Both APIs also compare errors with a relative limit, an optional absolute
floor and an optional guard band. These tests check the selected mathematical
model and decision rule. Six additional curve cases explicitly correlate the
sorted point corrections and live reading. They check the reference slope,
exact cancellation at one third, signed extrapolation weights, the right-hand
derivative at an interior knot and conversion between amperes and milliamperes.

For 32 cases each writer exports two D-SI tables in both `si:realList` and
`si:realListXMLList` form, plus the live and corrected mCBOR Tag 44252 readings.
The suite validates each table against the imported D-SI schema. The other
library reconstructs the curve from XML and evaluates the binary input,
then checks the separately decoded corrected reading. This gives 128 transfers
across both directions. Browser runs replay the checked Node results and
the .NET exports in Chromium, Firefox and WebKit.

```sh
python conformance.py --suite metrology --strict
python conformance.py --suite metrology --extended --strict --export
node runners/browser.mjs --metrology
```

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

[Phase 20](generated_suite.py) uses independent random streams per seed and
index. Cases 0–99 retain the original scalar and tabular generator, including
legacy uncertainties, interval bounds and invalid dates, decimals or versions.
[Cases 100–999](vectors/generated.py) vary Cartesian and polar values, decimal
scale, shared and individual bivariate uncertainties, covariance matrices,
QUDT and SIDF references, correlated constants and nested DCC and D-SI lists.
Each kind of list nests two to five levels deep, including mixed documents.

| Run | Base indices | Certificates | XSD edits | Signed sources |
| --- | --- | ---: | ---: | ---: |
| CI, seed 340 | 0–19 and 100–179 | 100 | 160 | 10 |
| Nightly, workflow run number | 0–999 | 1,000 | 1,800 | 114 |

Replay an index with the seed in the report. The same index selects the
same source, edits and signing scenarios. Signing keys are fresh on each run.

```sh
python conformance.py --suite generated --extended --seed 340 --strict --export
node runners/browser.mjs --generated
python conformance.py --suite generated --seed 340 --case 119 --strict --export
node runners/browser.mjs --generated
```

**P2.11** adds [two independent edits](vectors/generated_mutations.py) to
each new source. One must remain XSD-valid and one must fail. The generator
uses the actual declaration at a particular occurrence to choose optional
or mandatory children, repetition, sequence order, ID syntax, lexical
boundaries and individual list items. The pinned PTB schema, DCC.NET
(tree and stream), DCC.TS and three browsers check the predicted verdict.
These edits test schema validity only. A legal repetition can still change
the dimensions of a covariance matrix.

**P2.12** checks valid base documents against the source after XML
serialization, canonicalization and all four .NET/TypeScript mCBOR-DCC
round trips. Comparisons include attributes, child order, repeated
occurrences, exact decimal strings, canonical XML and encoded bytes.
A [sample across all ten new families](generated_signatures.py) is signed
by both peers with P-256 in XMLDSig and COSE_Sign. Both peers and all
three browsers check the original with trusted and embedded-only keys,
then reject a one-byte change to the identifier and, for COSE, a changed
signature byte. The altered payload must still pass XSD. These checks
separate integrity and authentication and leave Schematron to its own suite.

Export writes `results/generated.json` for the package matrix and
`results/generated-checks.json` for schema edits and public signature
fixtures. A single-case export replaces both. The first two native failures
are reduced by shortening columns together, deleting subtrees and simplifying
values. Trials preserve the XSD verdict and failing property. Signed trials
use newly signed sources. The limit is 40 candidate trials per failure.
See `generated.reductions` and the `results/generated-<seed>-<index>*`
files for the original XML, reduced XML and replay metadata. Browser errors
include the seed and case ID. Reduction runs on native comparisons.

## D-SI uncertainty round trips

The [uncertainty suite](uncertainty_suite.py) reads expected measurement fields
from the original XML before either library sees it. Both libraries could
otherwise agree on identical bytes after losing the same field. The suite
checks the 3.4.0-rc.4 profile with 23 positive and 12 negative documents.

- Preserve the deprecated D-SI choices `expandedUnc` and `coverageInterval` and
  their `XMLList` forms. The [binary kinds](MCBOR-DCC.md) distinguish them from
  modern uncertainties. Older readers need an update to decode these two kinds.
- Check every column independently, including both distribution parameters
  and degrees of freedom. A single token applies to every row. Otherwise the
  column must have one token per reading. Compare expanded values in order,
  retaining decimal scale. The spelling of shared columns can change.
  The cases cover finite decimal magnitudes and factors. The models reject
  `NaN` for those two fields. The suite also exercises `NaN` for probability
  and `NaN` and `INF` for degrees of freedom.
- Validate the original, rewritten, canonical and cross-decoded XML. Compare
  both encoders and all four mCBOR-DCC writer/reader combinations. Sign the
  original and rewritten XML separately and verify each with the peer library.
- Require the expected `MU-COUNT` or `MU-PARAMETERS` finding on XSD-valid
  length mismatches and reject them during parsing and encoding.

CI and Nightly run these checks and replay the exported cases in Chromium,
Firefox and WebKit. After the build, run just this group with

```sh
python conformance.py --suite uncertainty --strict --export
node runners/browser.mjs --uncertainty
```

## Run locally

Use Git, Python 3.14, Node.js 26 with npm, the .NET 11 SDK and stable Rust with Cargo.
Cargo fetches the pinned [MetrologicalCBOR.RS](https://github.com/Vanaheimr/MetrologicalCBOR.RS)
revision during the first build.
The adapter build passes the absolute MetrologicalCBOR project path to both
NuGet restore and compilation. CI uses a fresh package directory to catch
accidental dependencies on locally published packages.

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
python conformance.py --profile mldsa87-ed448-shake256
python conformance.py --suite signatures --require-pq --export
python conformance.py --suite signatures --extended --require-pq --export
node runners/node_modules/playwright/cli.js install chromium firefox webkit
node runners/browser.mjs
python conformance.py --suite composite --extended --require-pq --export
python conformance.py --suite schematron --strict --export
python conformance.py --suite metrology
python conformance.py --suite rust --strict --extended
python conformance.py --suite mcbor --export
python conformance.py --extended --strict
python conformance.py --suite xml --raw-ptb --strict
```

The build installs Python dependencies, runs `npm ci` in each Node project
and builds the .NET and Rust adapters. Repeat it after changing submodule revisions.
Once built, both profiles run offline. New failures exit nonzero. In the
default mode, `upstreamDeviations` records the unmodified PTB failures with
`passed: false`. Adapted checks have separate names. `--strict` fails on
known deviations in the selected mode. The last command above checks raw
upstream conformance and currently exits nonzero. Each completed run replaces
`results/report.json` with revisions, vector IDs, expected validity, verdicts
and details. Use `--case ID` to replay even an extended XML case, or
`--profile NAME` to replay one signature or composite profile. Use `--export`
to write fresh XML files under `results/inputs/` and `results/signatures/`.

The default run includes all suites. Use `--suite xml` for the XML and
CBOR matrix alone. On hosts without .NET ML-DSA support the report
lists the skipped .NET PQ group. Node and DCC.NET-Portable still exercise
the selected composite profiles and
all selected standalone classical profiles run in both directions. Use `--require-pq` to make
this gap fatal and require `dotnet` for the four core composite profiles.

## GitHub Actions

- [CI](.github/workflows/ci.yml) runs the pinned suite on Ubuntu 26.04 and Windows
  for pushes and pull requests to `master`.
  The Linux job uses `--require-pq`.
- [Nightly](.github/workflows/nightly.yml) runs at 03:37 UTC on both platforms.
  It updates the six implementation and dependency checkouts to their remote
  default branches for that run, keeps the PTB XSD pinned and adds the full
  structural mutation matrix, 32 decimal scale cases, all 35 dual-hybrid profiles
  and the full composite provider matrix. Both Nightly jobs use `--require-pq`.

Each run resolves submodule commits once on Ubuntu and transfers them to both
test jobs as Git bundles. Windows needs no direct connection to the PTB GitLab
server. Both jobs check the pinned revisions, including the PTB XSD on Nightly.
Both workflows support manual dispatch, run the adapted suite with `--strict`,
list the original PTB failures in the job summary and retain JSON reports
and XML inputs for 14 days.

### Diagnosing PTB GitLab connectivity

The `sources` job records Git connections to `gitlab1.ptb.de:443` during the
normal checkout. It sends no extra Git requests to PTB. After a failure,
open the affected **run attempt**, then inspect **Set up job** for the
runner's cloud, region and worker ID. The job summary and the
`ptb-connectivity-<attempt>` artifact contain the filtered report. The
workflow reserves time to publish it even when the checkout step hits
its 12-minute timeout. A cancelled runner may leave only the live log.

- `resolved_ips` records the runner's DNS snapshot. `transport` contains UTC
  events from [Git's curl trace](https://git-scm.com/docs/git#Documentation/git.txt-GITTRACECURL).
  The batch distinguishes pinned checkouts from Nightly updates and retries.
  A `trying` event identifies an attempted address. A `connected` event
  records a connection reported by curl. Parallel requests can interleave.
- `git_errors` contains the original PTB connection errors and their UTC
  arrival times on stderr. Git can buffer these lines during parallel clones.
  Use the trace for connection timing and the Git error for the repository URL.
- On GitHub-hosted runners, `egress_at_ipify` records the public address seen
  by [ipify](https://www.ipify.org/) for each resolved address family when
  available. These HTTPS lookups send no repository data. The route and NAT
  address seen by PTB may differ. Only PTB can confirm the source at its edge.

The [diagnostic script](ptb_diagnostics.py) exports only selected events.
Raw traces stay in the runner's temporary directory. Headers, cookies,
query strings and response bodies are excluded from the artifact. Missing
diagnostic data does not change checkout success or failure.

## Other readers considered

[Awazira.PDF](https://awazira.com/products/pdf/docs/industrial/conformity)
documents a DCC 3.4.0 reader. Its handling of the exact release candidate
needs verification before adding it. The published examples for
[Siemens PyDCC](https://github.com/siemens/pydcc) and
[MZW-DCC](https://github.com/Zwernemann/MZW-DCC) do not establish support
for this baseline. None of these candidates contributes to the verdicts.
