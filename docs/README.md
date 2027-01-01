# Conformance suite guide

[Project overview](../README.md) · [Run locally](running.md) · [Implementation coverage](implementations.md) · [Findings](FINDINGS.md) · [Roadmap](ROADMAP.md)

Run `python conformance.py --suite NAME --strict` from the repository root.
Omit `--suite` for all topics. Add `--extended` for the larger Nightly matrix.

## Choose a suite

| `--suite` | What it checks |
| --- | --- |
| [`xml`](xml.md) | PTB schema validation, document exchange, scalar CBOR and [mutations](generation.md#mutation-tests) |
| [`uncertainty`](xml.md#d-si-uncertainty-round-trips) | Univariate and tabular D-SI uncertainty fields across XML and binary round trips |
| [`paths`](schema.md#xsd-paths-and-data-preservation) | Reachable XSD paths and fields preserved by each reader |
| [`constraints`](schema.md#xsd-facets-and-combinations) | Facets, boundaries and valid or invalid combinations of elements |
| [`generated`](generation.md#generated-certificates-and-reduction) | Seeded documents, mutations, signature checks and reduction of failures |
| [`schematron`](schematron.md) | PTB rules, the local profile and metrological assertions |
| [`golden`](golden.md) | Canonical XML, deterministic CBOR, COSE and byte comparisons |
| [`mcbor`](binary.md) | Whole-document mCBOR-DCC and COSE signatures |
| [`signatures`](signatures.md) | XMLDSig, classical and post-quantum signatures, hybrid profiles and private key exchange |
| [`private-keys`](signatures.md#private-key-exchange) | Encrypted PKCS#8 exchange with XMLDSig and COSE proofs across all three libraries |
| [`composite`](signatures.md#atomic-composite-ml-dsa) | Atomic Composite ML-DSA and provider coverage |
| [`verification`](verification.md#independent-document-verdicts) | Signature validity, trust and document acceptance |
| [`resources`](verification.md#resource-limits) | Resource limits on parsing, verification and calculations |
| [`metrology`](metrology.md) | Calibration curves, uncertainty budgets, Monte Carlo propagation and conformity decisions |
| [`rust`](implementations.md#rust-interoperability) | D-SI and whole-document XML and mCBOR exchange, nested XMLDSig and COSE, first-order GUM |

## Work with the results

- [Exchange encrypted signing keys and measure browser crypto](benchmarks.md#browser-signature-benchmarks) with Rust Wasm and TypeScript.
- [Compare native, browser and signature benchmarks](benchmarks.md) and [track latency and memory regressions](benchmarks.md#performance-history).
- [Run browser tests](browsers.md) in Chromium, Firefox and WebKit or [compare npm packages](browsers.md#browser-package-matrix).
- [Reproduce a generated failure](generation.md#generated-certificates-and-reduction) with its seed and case number.
- [Inspect XSD coverage](schema.md#xsd-paths-and-data-preservation) or [review the Schematron rule inventory](../schematron/INVENTORY.md).
- [Compare raw and adapted PTB results](FINDINGS.md) or [diagnose a GitLab checkout failure](running.md#diagnosing-ptb-gitlab-connectivity).

## Reference material

- [Frozen vectors and maintenance rules](../vectors/golden/README.md)
- [mCBOR-DCC v1 format specification](MCBOR-DCC.md)
- [DCC and COSE cryptography APIs](CRYPTO.md)
- [CI and Nightly configuration](running.md#github-actions)
