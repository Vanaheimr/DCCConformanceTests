# Lossless mCBOR-DCC (v1) and COSE_Sign multi-signatures

[Documentation](README.md) · [Project overview](../README.md)

The [mCBOR-DCC suite](../suite/crypto/mcbor_suite.py) verifies the deterministic binary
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
  cross-process co-signing in every order between DCC.NET, DCC.TS and DCC.RS), and
  all 18 RFC 10073 Atomic Composite ML-DSA profiles. Security mutations verify
  rejection of wrong keys, tampered embedded SPKI, 1-ULP Tag `44252` payload edits,
  altered Tag `44252` decimal scale (`800.00` vs `800.000`), stripped hybrid
  co-signature components, `alg`-header downgrade to `unprotected`, corrupted
  signature bytes, non-minimal CBOR tags/integers, unsorted or duplicate CBOR map
  keys, trailing bytes, and indefinite-length CBOR arrays.
- **`COSE_Sign` interoperability with [COSE.NET](../libs/COSE.NET) (`CoseNetInteropTests.cs`) and [@vanaheimr/cose](../runners/cose-ts-cli.mjs):**
  Exchanges RFC 9052 `COSE_Sign` envelopes in all directions between `COSE.NET`
  (`COSESign`), `@vanaheimr/cose` (`CoseSign`), DCC.RS via COSE.RS, DCC.NET and DCC.TS across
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
  X.509 subject extraction). Rust verifies the same leaf pins and embedded
  certificates. An ephemeral issuer certifies the public Ed25519 fixture key
  for Rust signing tests with both bindings. An independent CBOR check compares the ordered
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
  Standard XML whose original W3C XMLDSig signatures validate in DCC.RS, DCC.NET
  and DCC.TS (while corrupted inner XMLDSig blocks are still rejected even under
  a valid outer `COSE_Sign`). Non-canonical pretty-printed signed XML is rejected
  by default unless `stripNonCanonicalXmlSignatures` is explicitly requested.
- **Wire-size & throughput benchmarks:** Across the shared vector and the five
  Good-Practice certificates, unsigned `mCBOR-DCC` reduces certificate size by
  **61 % – 71 %** compared to formatted DCC-XML (**36 % – 53 %** vs minified
  Canonical XML), cuts P-256 signature framing overhead by **5.1×** (`212 B` vs
  `1,091 B`), and speeds up validated decoding by **~2.5×** (see
  [MCBOR-DCC.md §7](MCBOR-DCC.md#7-wire-size--throughput-comparison-dcc-xml-vs-mcbor-dcc-v1)).

For current results across all three implementations, use the
[native performance and memory benchmarks](benchmarks.md). These time complete
conversions including serialization.

Run the binary suite alone with `python conformance.py --suite mcbor --export`
or `python conformance.py --suite mcbor --extended`.
