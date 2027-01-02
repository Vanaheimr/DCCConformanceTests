# Verification and resource limits

[Documentation](README.md) · [Project overview](../README.md)

## Independent document verdicts

[Verification cases](../suite/crypto/verification_suite.py) compare 12 fields of each native
XMLDSig and COSE result against explicit expectations. DCC.NET, DCC.TS
and DCC.RS issue documents with ephemeral P-256 keys. Each writer has
21 cases per format, plus two cases per format for the second co-signer.
All six ordered pairs participate. .NET and TypeScript also supply authentic
COSE payloads with invalid schema versions. Rust refuses to sign such inputs.
All three readers check all 140 cases, giving 5,040 field comparisons.
Chromium, Firefox and WebKit repeat the matrix with DCC.TS and DCC.RS
WebAssembly and add 16 live cases per reader for pinned, embedded and
empty key lists and an unmet hybrid requirement.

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
against tolerances still requires a separate [decision rule](metrology.md#conformity-statements-in-complete-certificates).
This group uses caller-provisioned key pins. A separate [X.509 matrix](signatures.md#offline-x509-certificate-paths)
checks the same distinction between integrity and authentication with independent CA anchors.

Both CI and Nightly include these checks. To run just this group after building

```sh
python conformance.py --suite verification --strict --export
node runners/browser.mjs --verification
node runners/wasm.mjs --verification
```

## Resource limits

The [resource suite](../suite/resource_suite.py) runs 444 cases in CI and Nightly.
All three libraries issue XMLDSig and COSE documents. Native Rust, .NET,
Node, browser TypeScript and WebAssembly consume the same inputs. Python measures
XML with Expat and walks the original CBOR bytes, counting tags and map
keys. A budget equal to the measured cost must succeed. One unit less
must produce the expected resource error. The extra unit checks that
looser limits still accept the same document.

| Operation | Cross-implementation budgets |
| --- | --- |
| XML | 16,777,216 UTF-16 code units, root depth 1 through 128, 250,000 elements, 128 attributes per element including namespace declarations |
| mCBOR-DCC and COSE | 32 MiB input, depth 64 starting at zero, 1,000,000 items per decoded object, 16 MiB per string, 1,000,000 array entries or map pairs subject to the total item budget |
| XMLDSig and COSE | 32 signatures per list, 256 candidate key attempts per verification |
| Metrology | 64 matrix dimensions, 4,096 characters per exact numeric token, 1,000,000 observations or trials, 2,000,000 scalar values |

Rust additionally caps XML at 8 MiB of UTF-8 and 100,000 DOM nodes.
The strictest applicable limit wins. The source XML bounds apply to each
embedded signature before wrapping it. The internally reconstructed Rust
document has its own XML limits.

The tests distinguish source length from UTF-8 byte length, count CBOR
objects inside protected headers and attached payloads separately, and
apply all four XML limits to original embedded signature blocks. Co-signed
documents check that both signature and key-attempt budgets span signers. Inspecting a COSE payload checks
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
node runners/wasm.mjs --resources
```

The requests, expected error categories and call counts are in
`results/resources.json`. The three native runners contribute 1,332 checks
to `results/report.json`. The WebAssembly runner also checks 16 fresh browser
cases per reader at and below the one-signature and one-attempt boundaries.
See `resources` and `resourcesExchanges` in `results/wasm.json`.
