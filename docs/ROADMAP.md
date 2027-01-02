# DCC conformance roadmap

[Documentation](README.md) · [Project overview](../README.md)

- [Rust port](#rust-port)
- [DCC Validator](#dcc-validator)
- [Metrology and validation](#metrology-and-validation)
- [Restore and D-SI data preservation](#restore-and-d-si-data-preservation)
- [Interoperability and auditability](#interoperability-and-auditability)
- [Schema coverage and regression fixtures](#schema-coverage-and-regression-fixtures)
- [Other completed work](#other-completed-work)
- [Open and deferred work](#open-and-deferred-work)
- [Proposed next phases](#proposed-next-phases)

The suite targets DCC 3.4.0. The current [schema baseline](../README.md#digital-calibration-certificate-conformance-tests)
is PTB 3.4.0-rc.4 with D-SI 2.3.0. Keep the schema pins, version guards,
fixtures and all three library bundles in sync for any later migration.

## Rust port

The [Rust profile](implementations.md#rust-interoperability) runs against [DCC.RS](../libs/DCC.RS).
CI and Nightly exchange complete XML and mCBOR-DCC certificates in both directions
with DCC.NET and DCC.TS. All three run the first-order GUM reference models.
The [signed-zero profile](MCBOR-DCC.md#31-exact-decimals--ieee-non-finite-tokens-dsinumber)
covers scales 0–28. Three [fixed Nightly cases](generation.md#generated-certificates-and-reduction)
also guard phase lists, constants and imaginary components in all three libraries.

| ID | State | Scope |
| --- | --- | --- |
| R1 | Implemented | [Exact D-SI numbers, prefix conversions and uncertainty models](https://github.com/Vanaheimr/DCC.RS/tree/master/src/dsi), including correlations, dependencies and covariance data. |
| R2 | Implemented | [Result quantities](../suite/rust_quantities.py), compact and explicit lists, complex values, constants, intervals, hybrids and nesting. [Tests](../tests/test_rust_quantities.py) require all 320 D-SI transitions in result payloads. |
| R3 | Implemented | [Offline XSD validation](../libs/DCC.RS/src/schema.rs) against all three embedded schemas, including [constraint probes](../suite/schema/constraint_suite.py) and structural mutations. |
| R4 | Implemented | [Owned DCC model](../libs/DCC.RS/src/model) for all four rings, ordered choices, XML extensions and opaque signatures. [Canonical exchange](../suite/rust_documents.py) covers 839 transitions and 111 frozen XML documents. |
| R5 | Implemented | [Whole-document mCBOR-DCC v1](../suite/rust_mcbor.py), 111 frozen payloads, [13 wire variants](../vectors/mcbor-dcc-v1.json), rejection tests and browser exchange. |
| R6 | Implemented | [XMLDSig](signatures.md) with exclusive canonicalization, signing, co-signing, independent key trust and the 94-profile Nightly matrix. |
| R7 | Implemented | [COSE_Sign](MCBOR-DCC.md#6-native-mcbor-multi-signatures-cose_sign-cbor-tag-98) via COSE.RS, protected headers, AAD, SPKI and leaf certificate pins, golden bytes and browser exchange. |
| R8 | Implemented | [Native Schematron](schematron.md#native-validation-and-exchange), scalar and joint [DCC decisions](metrology.md#joint-conformity-of-several-properties), canonical XML and mCBOR-DCC exchange with .NET, Node and browsers. |
| R9 | Implemented | [WebAssembly execution](browsers.md#rust-webassembly) with DCC.TS in Chromium, Firefox and WebKit. [DCCValidator](../libs/DCCValidator) uses both implementations locally. |
| R10 | Implemented | [Scalar Monte Carlo](metrology.md#monte-carlo-propagation-under-gum-supplement-1) in Rust and WebAssembly, fixed and adaptive trials, correlated inputs, D-SI samples and intervals. [Scalar reference](../vectors/monte_carlo.py). |
| R11 | Implemented | [Joint Monte Carlo](metrology.md#joint-monte-carlo-propagation-under-gum-supplement-2) in Rust and WebAssembly, covariance, rank, adaptive convergence and D-SI regions. [Projection reference](../vectors/joint.py) and [browser checks](../suite/metrology/wasm_checks.py). |
| R12 | Implemented | [GUM validation](metrology.md#validate-gum-results-with-monte-carlo) under JCGM 101 section 8 in Rust and WebAssembly, including adaptive stopping and D-SI interval exchange. [Reference](../vectors/validation.py). |
| R13 | Implemented | [JCGM 106 assessment](metrology.md#conformity-assessment-and-decision-risks) in Rust and WebAssembly, including specific and global risks, capability and D-SI exchange. [Reference](../vectors/conformity.py). |
| R14 | Implemented | [Effective degrees of freedom, Student-t factors and signed budgets](metrology.md#effective-degrees-of-freedom-and-uncertainty-budgets) in Rust and WebAssembly. [Independent factors](../vectors/gum_budget.py) and two D-SI matrix formats. |
| R15 | Implemented | [Calibration curves and maximum permissible errors](metrology.md#calibration-curves-and-permissible-errors) in Rust and WebAssembly. [Reference cases](../vectors/calibration.py), D-SI tables and mCBOR readings. |
| R16 | Implemented | [Scalar and joint decisions](metrology.md#conformity-statements-in-complete-certificates), specific and global joint risks and XML/mCBOR-DCC statement checks in native Rust and WebAssembly. [Direct browser exchanges](browsers.md#rust-webassembly) with DCC.TS and DCC.NET. |
| R17 | Implemented | [Verification verdicts and resource limits](verification.md) across all three implementations. Rust and TypeScript replay both matrices and exchange fresh XMLDSig and COSE documents in three browsers. |
| R18 | Implemented | [Encrypted PKCS#8 exchange](signatures.md#private-key-exchange) in all six directions among native DCC.RS, DCC.NET and DCC.TS, including 59 single and 35 dual profiles. |
| R19 | Implemented | [Generated certificates and paired XSD mutations](generation.md#generated-certificates-and-reduction) in native Rust, .NET and TypeScript. Nine paths per format, canonical byte comparisons, signed controls and targeted failure reduction. |
| R20 | Implemented | [Browser replay and fresh signatures](generation.md#browser-exchange) with Rust WebAssembly and TypeScript in Chromium, Firefox and WebKit. All three native readers verify browser output. |
| R21 | Implemented | [XMLDSig and COSE proofs after private key exchange](signatures.md#private-key-exchange) for all 94 profiles in six directions. Each exporter checks both signatures with its original keys. |
| R22 | Implemented | [Performance and memory benchmarks](benchmarks.md) for four XML and mCBOR-DCC conversions in Rust, .NET and Node.js. [CI and Nightly](../tools/benchmarks.py) verify exact outputs and report distributions and peak resident memory. |
| R23 | Deferred | Prepare publication on crates.io and a standalone npm package for WebAssembly. |
| R24 | Implemented in DCC.RS | [Reuse compiled validation models and avoid duplicate XML checks](benchmarks.md#rust-validation-and-serialization). Retain schema validation, resource limits and byte comparisons. |
| R25 | Implemented | [Signature benchmarks](benchmarks.md#signature-benchmarks) for all 94 profiles in three implementations, seven stages and authenticated cross-verification in both formats. |
| R26 | Implemented | [Browser benchmarks](benchmarks.md#browser-conversions) for DCC.RS WebAssembly and DCC.TS in Chromium, Firefox and WebKit. Compare reference bytes, latency and process tree memory across 48 CI and 120 Nightly combinations. |
| R27 | Implemented | [Historical comparisons](benchmarks.md#performance-history) for native conversions, signature operations and browsers. Per-platform snapshots, offline trend charts, regression warnings and [decision tests](../tests/test_benchmark_history.py). |
| R28 | Implemented | [Encrypted browser exchange](signatures.md#encrypted-browser-exchange) between DCC.RS Wasm and DCC.TS. Import in both directions, compare SPKIs, sign XMLDSig and COSE with the imported keys and authenticate both proofs. |
| R29 | Proposed | Test scalability with large measurement series and attachments. Explore streaming XML and mCBOR-DCC and measure peak memory and latency against the existing whole-document readers. |
| R30 | Proposed | Include additional independent DCC implementations in bidirectional exchanges. Document supported profiles and compare reconstructed documents with the source. |
| R31 | Implemented | [Browser crypto benchmarks](benchmarks.md#browser-signature-benchmarks) across three engines, seven stages and 21 CI or 94 Nightly profiles, including historical comparisons. |

## DCC Validator

The [live validator](https://vanaheimr.github.io/DCCValidator/) runs both
implementations locally. The [validator guide](../libs/DCCValidator/README.md#document-tree-and-comparison)
describes the document tree, measurements and comparison report. Unimplemented items below are proposals.

| ID | Scope |
| --- | --- |
| V1 | Implemented. Searchable XML and decoded document trees with navigation between findings, nodes and source positions. [Browser tests](../libs/DCCValidator/tests/browser.mjs). |
| V2 | Implemented. [Interactive readings, calibration curves and uncertainty intervals](../libs/DCCValidator/README.md#measurements-and-matrices) with zoom, axis selection and tree navigation. |
| V3 | Implemented. Covariance and correlation heatmaps, PSD diagnostics and source links. [Projection tests](../libs/DCCValidator/tests/measurements.mjs) and [browser checks](browsers.md#rust-webassembly). |
| V4 | Implemented. [Interactive GUM and Monte Carlo calculations](browsers.md#uncertainty-and-conformity-laboratory) with correlated inputs, seeded sampling, histograms and DCC.TS vs Rust WebAssembly comparisons. |
| V5 | Implemented. Two-sided tolerance and acceptance limits, fixed or uncertainty-based guard bands and four decision modes on a shared scale. [Boundary tests](../libs/DCCValidator/tests/lab.mjs). |
| V6 | Implemented. Side-by-side verdicts, paired findings, provider diagnostics, encoding differences and JSON evidence. [Comparison tests](../libs/DCCValidator/tests/inspector.mjs). |
| V7 | Implemented. [Offline certificate paths](signatures.md#offline-x509-certificate-paths), per-signer evidence, configurable PEM trust anchors and UTC verification time in both browser engines. |
| V8 | Offline progressive web app. |
| V9 | Local batch processing of multiple certificates. |
| V10 | Printable PDF validation report. |

## Metrology and validation

| Phase | State | Deliverable and evidence |
| --- | --- | --- |
| 1–3 | Done | [Schematron](schematron.md#schematron-for-dcc-340-rc4) rule inventory, PTB comparison, local profile and fixtures. See the [inventory](../schematron/INVENTORY.md). |
| 4 | Done | [Native Schematron](schematron.md#native-validation-and-exchange) in DCC.NET, Node and browsers with cross-reader checks. |
| 5 | Done | [Metrological assertions](schematron.md#metrological-rules) and full positive semidefiniteness checks on covariance matrices. |
| 6 | Done | [First-order GUM](../vectors/gum.py) for correlated inputs, Jacobians and output covariances. |
| 7 | Done | [Scalar Monte Carlo](../vectors/monte_carlo.py), fixed and adaptive trials, coverage intervals and D-SI exchange. |
| 8 | Done | [Joint Monte Carlo](../vectors/joint.py), correlated outputs, rank and coverage regions. |
| 9 | Done | [JCGM 101 section 8](../vectors/validation.py) validation of scalar GUM predictions with Monte Carlo. |
| 10 | Done | [JCGM 106](../vectors/conformity.py) scalar probabilities, specific and global decision risks. |
| 11 | Done | [ILAC-G8 and JCGM 106 decisions](../vectors/decisions.py) and complete XML and mCBOR-DCC statement exchange. The boundary choices and `DCC-Decision/1` description are local conventions. |
| 12 | Done | [Joint conformity](metrology.md#joint-conformity-of-several-properties) with rectangular and ellipsoidal regions, correlated samples, joint and individual statements. [Test vectors](../vectors/joint_conformity.py) cover .NET, Node, native Rust and browser interoperability. |
| 13 | Done | [Effective degrees and two-sided coverage](metrology.md#effective-degrees-of-freedom-and-uncertainty-budgets) with exact Welch–Satterthwaite truncation and [26 independent factor references](../vectors/gum_budget.py). |
| 14 | Done | [Signed uncertainty budgets](../tests/test_gum_budget.py) with covariance allocation, correlation coefficients, contribution fractions and D-SI matrix exchange. |
| 19 | In progress | [Offline X.509 paths and signature details](signatures.md#offline-x509-certificate-paths) across .NET, TypeScript, Rust and Wasm. Revocation evidence, trusted timestamps and long-term validation remain open. |
| 20 | Done for scalar, tabular, complex, nested and signed certificates | [Seeded generation and native failure reduction](generation.md#generated-certificates-and-reduction), [replay and reducer tests](../tests/test_generated.py) and package browser replay. |

## Restore and D-SI data preservation

| ID | State | Deliverable and evidence |
| --- | --- | --- |
| P0.1 | Done | [Runner restore](../build.py) uses the source project with an isolated NuGet cache in [CI](../.github/workflows/ci.yml). |
| P0.2 | Done | Both models preserve legacy expanded uncertainties and coverage intervals for scalar and XMLList input through [mCBOR-DCC](MCBOR-DCC.md). |
| P0.3 | Done | DCC.TS preserves both distribution parameters and degrees of freedom on standard, expanded and interval lists. |
| P0.4 | Done | Both parsers apply the shared or per-reading rule independently to each column, aligned with [MU-COUNT and MU-PARAMETERS](../schematron/dcc-3.4.0-rc.4.sch). |
| P0.5 | Done | [Source comparisons](../suite/schema/uncertainty_suite.py), cross-signing, four binary paths, [oracle tests](../tests/test_uncertainty.py) and [browser checks](xml.md#d-si-uncertainty-round-trips). |

## Interoperability and auditability

| ID | State | Deliverable and evidence |
| --- | --- | --- |
| P1.1 | Done | [Versioned corpus](../vectors/golden/README.md) with canonical XML, mCBOR-DCC, COSE, XMLDSig and [independent reference tests](../tests/test_golden.py). |
| P1.2 | Done | [Byte comparisons](golden.md#golden-vectors-and-byte-comparisons) of both writers and readers, including signing inputs and the reproducible Ed25519 fixture. |
| P1.3 | Done | [Independent verification verdicts](verification.md#independent-document-verdicts) for XMLDSig and COSE in .NET, Node, native Rust and three browsers with WebAssembly. Strict document acceptance and instrument decisions remain separate. |
| P1.4 | Done | [Resource limits](verification.md#resource-limits) for XML, mCBOR-DCC, COSE, verification and metrology. Shared boundary cases run in .NET, Node, native Rust and three browsers with WebAssembly. |
| P1.5 | Done | [Browser package matrix](browsers.md#browser-package-matrix) for checkout, tarball, pinned npm release and latest, with and without the optional crypto entry. |

## Schema coverage and regression fixtures

| ID | State | Deliverable and evidence |
| --- | --- | --- |
| P2.1 | Implemented | [Schema inventory and data preservation](schema.md#xsd-paths-and-data-preservation) with source-based comparisons and an enforced path baseline. Untested fields remain visible in the report. |
| P2.3 | Done | [Twelve frozen uncertainty cases](../vectors/golden/README.md#uncertainty-fixtures) covering legacy forms, mixed columns, missing probabilities and decimal scale. |
| P2.4 | Implemented | [D-SI graph completion](../vectors/dsi_paths.py) with 32 documents, one empty-wrapper probe and 12 negative cases. [The path suite](../suite/schema/path_suite.py) enforces all 320 D-SI transitions. |
| P2.5 | Implemented | [26 documents and 27 mutations](../vectors/dcc_paths.py) close 199 DCC gaps. The path suite requires all 450 DCC transitions independently of D-SI. |
| P2.6 | Implemented | [11 documents and 28 mutations](../vectors/xmldsig_paths.py) cover all 68 XMLDSig transitions. [Reference checks](../tests/test_xmldsig_paths.py) inspect the raw signature blocks, key data, certificate, CRL and mixed content. |
| P2.7 | Implemented | [44 additional golden documents](../vectors/golden/README.md#d-si-fixtures) with source, canonical XML and deterministic mCBOR-DCC. [Independent assertions](../tests/test_golden.py) inspect the wire values. |
| P2.8 | Implemented | [26 DCC documents](../vectors/golden/README.md#dcc-fixtures) and [11 XMLDSig documents](../vectors/golden/README.md#xmldsig-fixtures) bring the corpus to 111. [Reference tests](../tests/test_dcc_paths.py) check IDs, reference order, formula bounds, attachments and XML namespace scope. XMLDSig verdicts are independent of schema validity. |
| P2.9 | Implemented | [Facet and boundary cases](../vectors/xsd_constraints.py) exercise all 54 explicit facets plus lists and built-in lexical constraints. |
| P2.10 | Implemented | [Structural combinations](../vectors/xsd_structure.py) cover all 48 declared choices, sibling combinations, sequence order, repetitions, substitutions and administrative permutations. [Independent tests](../tests/test_constraints.py) check the inventory and reference results. |
| P2.11 | Implemented | [Schema-guided mutations](../vectors/generated_mutations.py) pair valid and invalid edits at concrete occurrences. The PTB XSD, all three native libraries and both browser implementations check the predictions. |
| P2.12 | Implemented | [Seeded complex and nested measurements](../vectors/generated.py), [XMLDSig and COSE assessments](../suite/generated_signatures.py), [browser replay](../runners/browser-generated.mjs) and [regression tests](../tests/test_generated.py). |

The [measurement corpus](schema.md#complex-quantities-constants-and-nested-lists)
adds 44 documents and 21 structural mutations to P2.1. The minimum now
covers 2,369 concrete paths and all 839 transitions including the entry point.
The [path suite](../suite/schema/path_suite.py) enforces coverage for each namespace and
the whole graph. The [constraint matrix](schema.md#xsd-facets-and-combinations)
adds 2,704 cases on 2,580 distinct documents. Exhaustive recursive depths,
arbitrary repetitions and combinations across distant subtrees remain outside
the finite matrix.

## Other completed work

- [Shared XML vectors](xml.md#shared-vectors), PTB XSD comparison, round trips, [mutation tests](generation.md#mutation-tests), CI and extended Nightly checks.
- [XML signatures](signatures.md#xml-signatures) and [private key exchange](signatures.md#private-key-exchange) with classical, post-quantum, dual-hybrid and atomic composite profiles. See the [signature profiles](signatures.md) for provider coverage.
- [Lossless mCBOR-DCC and COSE](MCBOR-DCC.md), including COSE.NET and cross-version COSE.TS checks.
- [Calibration curves and maximum permissible errors](metrology.md#calibration-curves-and-permissible-errors) in .NET, TypeScript and Rust.

## Open and deferred work

| Topic | Next action |
| --- | --- |
| PTB reader differences | Keep raw and adapted results visible. Retire the targeted adaptations when the three original checks for [XML-01 and JS-01](FINDINGS.md) pass upstream. NET-01 through NET-03 are resolved. |
| PTB GitLab connectivity | Continue [monitoring](running.md#diagnosing-ptb-gitlab-connectivity) all source attempts. The [first Nightly attempt](https://github.com/Vanaheimr/DCCConformanceTests/actions/runs/50842337593/job/156917526429) timed out on Azure, the [retry](https://github.com/Vanaheimr/DCCConformanceTests/actions/runs/50842337593/job/156926749991) succeeded. The cause remains open. |
| DCC and COSE ownership | Deferred by agreement. Revisit the [architecture proposals](CRYPTO.md) before introducing new runtime dependencies. |
| Decision interchange | Document and version local conventions. Check for an agreed external profile before claiming portability beyond these implementations. |

## Proposed next phases

The following ideas have no implementation commitment or release date.

| Phase | Candidate scope |
| --- | --- |
| 15 | Weighted and generalized least squares, inverse calibration, residuals and uncertainty bands. |
| 16 | Drift, stability and time-dependent uncertainty. |
| 17 | Metrological traceability and propagation across chains of calibration certificates. |
| 18 | Instrument history and comparison of successive calibrations. |

Another candidate is broader unit algebra.

When closing a phase, link its executable evidence here and update the
[suite documentation](README.md) with its scope, limitations and test coverage. Use
[GitHub Actions](https://github.com/Vanaheimr/DCCConformanceTests/actions)
for live CI and Nightly results.
