# Implementations and scope

[Documentation](README.md) · [Project overview](../README.md)

## What runs

| Implementation | Role |
| --- | --- |
| [DCC.NET](https://github.com/Vanaheimr/DCC.NET) | Validate, round-trip, sign and verify DCC-XML and binary `mCBOR-DCC (v1)` (`COSE_Sign` Tag `98`) |
| [DCC.TS](https://github.com/Vanaheimr/DCC.TS) | Validate, round-trip, sign and verify DCC-XML and binary `mCBOR-DCC (v1)` (`COSE_Sign` Tag `98`) in Node and browsers |
| [DCC.RS](https://github.com/Vanaheimr/DCC.RS) | [Offline XSD, canonical DCC-XML, XMLDSig, mCBOR-DCC v1, COSE, D-SI quantities, GUM, calibration and MPE](#rust-interoperability) |
| [PTB dcclib](https://gitlab1.ptb.de/d-ptb/dcc/dcclib) | Validate inputs and serialized documents against the PTB XSD using lxml, with an additional lexical check for Base64 attachments |
| [PTB dcc-js](https://gitlab1.ptb.de/d-ptb/dcc/development/dcc-js) | Exchange valid certificates with both Vanaheimr libraries, retrying two known namespace failures with equivalent prefixes |

[MetrologicalCBOR.NET](https://github.com/Vanaheimr/MetrologicalCBOR.NET) is a build dependency of DCC.NET.
The runners also exchange `COSE_Sign` envelopes with [COSE.NET](../libs/COSE.NET)
and [@vanaheimr/cose](https://www.npmjs.com/package/@vanaheimr/cose).
DCC.NET implements the envelope independently of COSE.NET. DCC.TS 0.7.0
uses COSE.TS 0.21.0 directly, so the standalone COSE.TS 0.17.0 runner
checks compatibility across versions. See the [crypto API comparison](CRYPTO.md).

The suite compares all three bundled DCC schemas with the independent PTB checkout and
checks that the bundled D-SI and XMLDSig schemas agree across libraries. Validation
uses local imports. No certificate is sent to a service.

## Rust interoperability

The [native Rust adapter](../runners/rust) joins the default CI and Nightly runs.
Use `python conformance.py --suite rust --strict` to run it separately.
Add `--export` to save scalar and GUM inputs in `results/rust.json`, the
quantity exchange in `results/rust-quantities.json` and the complete canonical
certificates in `results/rust-documents.json` and `results/rust-mcbor.json`.

### Offline schema validation and complete documents

The [Rust document checks](../suite/rust_documents.py) run 256 validation
cases in CI and 475 in Nightly. The model also has to reject every invalid
input. The separate `--suite constraints` run compares Rust with DCC.NET,
DCC.TS and the reference across 2,704 XSD cases in 2,580 distinct documents.

The model exchange uses 308 certificates in CI and 370 in Nightly. Eight XML paths
cover the three writers, Rust re-reading its output and bidirectional exchanges
between Rust and each peer. Each path must reach all 839 schema transitions
after comparison with the source and validation by the PTB reference.
This includes XMLDSig structure inside preserved signature blocks.
Every path checks the 111 frozen canonical XML files byte for byte.
Additional edits change administrative identifiers, result names and attachment
filenames in Rust. Both peers must reproduce the independently modified source.

The Rust reader validates the complete XML before constructing the model.
Signature blocks remain opaque. Signed XML that would change during
canonicalization must be retained in its original form. The .NET writer's
lowercase `utf-8` in the XML declaration is the only permitted difference.
The [signed exchange](../suite/crypto/mcbor_suite.py) also compares the
Rust bytes with the exact payload inside each peer's COSE envelope.
All three peers verify signatures explicitly through separate APIs.

### Rust signature exchange

The [Rust signature adapter](../runners/rust/src/signatures.rs) participates
in `--suite signatures`, `--suite composite`, `--suite golden` and
`--suite mcbor`. Run with `--extended` for all 59 single signatures and
35 dual profiles. The browser exchanges signed documents with native Rust.
The suites check trusted SPKI separately from embedded keys, verify exact
Ed25519 fixture bytes and run the external NIST and RFC 10073 vectors.
COSE certificate tests cover protected chains, protected leaf thumbprints,
matching SPKI and exact leaf pins. A separate [offline path matrix](signatures.md#offline-x509-certificate-paths)
checks independently configured CA anchors for both formats. The [private key exchange](signatures.md#private-key-exchange)
runs across native processes. A [browser exchange](signatures.md#encrypted-browser-exchange)
also runs directly between DCC.RS Wasm and DCC.TS. The `--suite rust` run also
rotates XML signing, COSE wrapping and final verification across all six
permutations of the three implementations, checking the source and an
altered measurement after reconstruction.

### Complete mCBOR-DCC payloads

The [binary exchange](../suite/rust_mcbor.py) adds five paths. Rust decodes
its own output and exchanges payloads in both directions with each peer.
All five paths require all 839 transitions, PTB XSD validation, comparison
with the source and byte-exact re-encoding. The golden suite also runs the
Rust adapter on the original XML, canonical XML and frozen bytes of all 111
documents. COSE messages remain separate.

The [wire variants](../vectors/mcbor-dcc-v1.json) replace the unique tag
44252 item in the frozen voltage payload. Each replacement is one complete
CBOR item, so no enclosing map or array length changes. Ten cases run across
all writers. Three additional representations cover both square-metre unit
encodings and positive scientific scale (see [findings](FINDINGS.md#binary-representations)).
The [independent tests](../tests/test_rust_mcbor.py) check decimal tuples,
unit identifiers, powers and deterministic CBOR. Eighteen mutations exercise
the framing, deterministic encoding, version checks, signatures and signed zero.

### D-SI result quantities

The [quantity checks](../suite/rust_quantities.py) use 139 certificates in CI
and 229 in Nightly. Both include the two signed-zero regressions. Generated
inputs use the run seed. The Rust adapter regenerates every D-SI result
subtree from typed data. It preserves the rest of the certificate, including
method parameters and reference lists. Preserved sections do not contribute
to the 320 required D-SI schema transitions.

- The source XML determines decimal text, component order, units, QUDT/SIDF
  references and effective precision after applying explicit row overrides.
  Checks distinguish point, shared and joint uncertainty. Each XML output
  must match the source and pass the pinned PTB schema. Shared uncertainty
  columns are compared after independent expansion.
- Both DCC.NET and DCC.TS read and write XML with Rust. Each also encodes
  the Rust XML as mCBOR-DCC for the other to decode. The suite checks exact
  bytes and passes the reconstructed XML back to Rust. Each peer also exchanges
  binary payloads directly with Rust in both directions. All nineteen checked
  paths must independently cover all 320 D-SI transitions.
- 46 malformed documents fail XSD and all three adapters. Another 12
  schema-valid documents have inconsistent uncertainty column lengths.
  The readers must reject those at the model layer.
- Rust also runs the 13 electrical conversion fixtures with independent
  expectations for volts, amperes, watts and incompatible dimensions.

### Scalar measurements and GUM

- DCC.RS exchanges 46 single-reading certificates and their binary measurements
  with DCC.NET and DCC.TS in both directions. The Rust writer rebuilds the
  `si:real` subtree from the decoded bytes. Each XML result must pass the PTB
  XSD and match the original document, including its administrative metadata.
- All three implementations encode and re-encode deterministic CBOR tag 44252.
  The [13 scalar fixtures](../vectors/mcbor.json) cover scale, prefixes and precision.
  Two independent CBOR constructions cover standard and expanded uncertainty.
- The other 31 fixtures use the [mCBOR-DCC map](MCBOR-DCC.md#35-d-si-v230-quantities-dsiquantity)
  for negative zero at scales 0 through 28 and two readings with uncertainty.
  Each decoder must reject alternate text encodings. The XSD checks distinguish
  a signed measurement from an unsigned uncertainty magnitude.
- Chromium, Firefox and WebKit encode the XML readings and decode the
  independent CBOR bytes. They verify the sign and exact re-encoding.
  Run `python conformance.py --suite rust --strict --export` followed by
  `node runners/browser.mjs --readings` to replay both scalar and quantity tests.
- The [GUM reference](../vectors/gum.py) supplies 34 models, including 17 invalid
  inputs. `--extended` adds 26 Gram matrices. Checks cover scalar and joint
  propagation, exact variances and signed cross-covariances.

The [Schematron suite](schematron.md#native-validation-and-exchange) runs
the same 98-rule profile on Rust, .NET and TypeScript. The
[decision adapter](../runners/rust/src/decisions.rs) also exercises every
scalar and joint decision case, including empirical and simulated joint
risks. The report counts document and non-document cases together in
`rustDecisionCases`. The metrology suite also
compares [scalar and vector simulations](metrology.md#monte-carlo-propagation-under-gum-supplement-1)
and exchanges D-SI samples, intervals and regions with both peers.
The Rust adapter validates GUM predictions with adaptive simulations and
assesses JCGM 106 conformity probabilities and specific and global risks.
[WebAssembly](browsers.md#rust-webassembly) adds in-browser XSD, Schematron,
XML, mCBOR-DCC, signatures, Monte Carlo, GUM validation and risk checks.
Both Rust targets check [document verdicts and resource budgets](verification.md)
using the shared signed documents from all three implementations.
Both Rust targets also compute [signed uncertainty budgets](metrology.md#effective-degrees-of-freedom-and-uncertainty-budgets)
and [calibration corrections and MPE](metrology.md#calibration-curves-and-permissible-errors).

## Other readers considered

[Awazira.PDF](https://awazira.com/products/pdf/docs/industrial/conformity)
documents a DCC 3.4.0 reader. Its handling of the exact release candidate
needs verification before adding it. The published examples for
[Siemens PyDCC](https://github.com/siemens/pydcc) and
[MZW-DCC](https://github.com/Zwernemann/MZW-DCC) do not establish support
for this baseline. None of these candidates contributes to the verdicts.
