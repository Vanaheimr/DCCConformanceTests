# Where DCC and COSE should share cryptography

[Documentation](README.md) · [Project overview](../README.md)

**DCC.TS 0.6.0 update.** DCC.TS now uses [COSE.TS 0.21.0](https://github.com/Vanaheimr/DCC.TS/blob/0c3127bfddc5b6d77fc390a0da9e8f4e4aa401b6/docs/cose.md)
for headers, envelopes and `Sig_structure`. The standalone runner still uses
COSE.TS 0.17.0 for cross-version checks. DCC.NET and COSE.NET retain separate
envelope implementations. The comparison and proposals below describe the
earlier DCC.TS 0.3.0 baseline.

**Rust update.** DCC.RS uses COSE.RS for COSE structures and several
signature primitives. Its native `SigningKey` API exchanges plain PKCS#8
DER and encrypted PEM for all 59 single profiles, including all 18
composites. The [exchange tests](signatures.md#private-key-exchange)
verify XMLDSig and COSE proofs with DCC.NET and DCC.TS for these 59
profiles and 35 dual profiles. The [browser exchange](signatures.md#encrypted-browser-exchange)
covers the same matrix. WebAssembly requires explicit opt-in for encrypted
private export and exposes no plaintext private key encoding.

**Original recommendation.** Keep DCC and COSE as peers. Share the code that operates
on keys and bytes. Keep the rules for constructing and trusting a signed
document in the library that understands its format. A DCC user should be
able to sign XML without installing a COSE message implementation.

## Comparison at DCC.TS 0.3.0

This comparison covers the DCC.NET working tree including private key
support, [COSE.NET at cac66df](https://github.com/Vanaheimr/COSE.NET/tree/cac66df89661a51774527b2435dc101c68240e9f),
the published [@vanaheimr/dcc 0.3.0](https://www.npmjs.com/package/@vanaheimr/dcc/v/0.3.0)
and the published [@vanaheimr/cose 0.17.0](https://www.npmjs.com/package/@vanaheimr/cose/v/0.17.0).
The counts below refer to [RFC 10073](https://www.rfc-editor.org/rfc/rfc10073.html)
profiles at the byte-signature layer. Protocol identifiers have separate registries.

| Library | Composite profiles | Key support and limits |
| --- | --- | --- |
| DCC.NET with DCC.Portable | 18 | XMLDSig (`DCCXmlSignature`) and `mCBOR-DCC` RFC 9052 `COSE_Sign` Tag `98` (`DCCMcborSignature`) across all 94 profiles. Raw, SPKI, plain and encrypted PKCS#8, PEM. Provider selection for generated and imported keys. |
| COSE.NET | 2 | ML-DSA-44 and -65 with Ed25519. Raw keys, SPKI, PKCS#8 PrivateKeyInfo and Bouncy Castle certificate/CSR adapters. Only the -44 pair has a COSE algorithm mapping (`-58`), verified continuously in bidirectional `COSE_Sign` interop with DCC.NET, DCC.TS and `@vanaheimr/cose`. |
| COSE.TS (`@vanaheimr/cose`) | 1 | ML-DSA-44 with Ed25519 (`-58`). Raw composite keys, message signing and verification, COSE keys and X.509 parsing. Verified continuously in `runners/cose-ts-cli.mjs` against DCC.NET, DCC.TS and COSE.NET. No general composite PKCS#8/PEM import and export API. |
| DCC.TS | 18 | XMLDSig (`DCCXmlSignature`) and `mCBOR-DCC` RFC 9052 `COSE_Sign` Tag `98` (`DCCMcborSignature`) across all 94 profiles in Node and browsers. Raw, SPKI, plain and encrypted PKCS#8, PEM and public key extraction from trusted certificates. |

The two COSE implementations use the requested value `-58` for ML-DSA-44
with Ed25519. [Draft 07](https://datatracker.ietf.org/doc/html/draft-ietf-jose-pq-composite-sigs-07)
requests that assignment. The [IANA COSE Algorithms registry](https://www.iana.org/assignments/cose/cose.xhtml#algorithms)
listed it as unassigned at review time. Keep that mapping explicitly provisional.
An RFC 10073 OID or XML signature URI alone does not authorize a COSE algorithm ID.

### Local interoperability checks

- DCC.NET and COSE.NET exchanged SPKI and PKCS#8 in both directions for
  both Ed25519 composites. Each library verified the other's signature
  over the same message with a nonempty context.
- DCC.NET and the published npm package verified each other's ML-DSA-44
  with Ed25519 signatures. Only public key bytes and signatures crossed
  the process boundary. The npm implementation also accepted both matching
  RFC vector contexts and rejected the mismatched context.
- **Continuous `COSE_Sign` (Tag `98`) envelope interoperability ([`mcbor_suite.py`](../suite/crypto/mcbor_suite.py) / `CoseNetInteropTests.cs` / `runners/cose-ts-cli.mjs`):**
  The `--suite mcbor` conformance suite links [COSE.NET](../libs/COSE.NET) into the .NET runner (`MetrologicalCBORProject` pointed at the shared `libs/MetrologicalCBOR.NET` checkout) and installs `@vanaheimr/cose` (`^0.17.0`) in `runners/package.json` only. Every CI and Nightly run exchanges full RFC 9052 `COSE_Sign` `mCBOR-DCC` envelopes bidirectionally across all four implementations (`COSE.NET`, `@vanaheimr/cose`, `DCC.NET`, and `DCC.TS`) over ECDSA (`ES256/384/512`), EdDSA (`Ed25519/Ed448`), RSA (`RS256..512`, `PS256..512`), pure ML-DSA (`-48..-50`), dual multi-signatures (`ES256 + ML-DSA-65`), and provisional `-58` (`ML-DSA-44-Ed25519`, including direct `COSE.NET <-> @vanaheimr/cose` cross-verification). Both DCC libraries implement RFC 9052 `Sig_structure` directly on `MetrologicalCBOR` without adding a runtime dependency on `COSE.NET` or `@vanaheimr/cose`.

COSE.NET has its own nested MetrologicalCBOR.NET pin. To reference both
libraries in one .NET build, set the MSBuild property
`MetrologicalCBORProject` to the absolute path of this checkout's
`libs/MetrologicalCBOR.NET/MetrologicalCBOR/MetrologicalCBOR.csproj`.
That configuration passed the local checks and avoids loading two copies
of the same assembly. The normal DCC build needs no nested checkout.

## Proposed ownership

| Owner | Responsibility | Next change |
| --- | --- | --- |
| Shared .NET library | RFC 10073 parameters, key operations, provider selection, signature encoding, context, SPKI, PKCS#8 and PEM | Extract [CompositeProfile](https://github.com/Vanaheimr/DCC.NET/blob/fbc2aecc809f9bcc824819d5f2ed35c2dee4ac40/DCC.Portable/CompositeProfile.cs), both parts of PortableCompositeKey and the key factory/imports from DCC.Portable. Keep Bouncy Castle optional for DCC core users. |
| DCC.NET | XMLDSig algorithm URIs, canonicalization, references, transforms, KeyInfo, XML policies and DCC validation | Keep `VerifyEmbedded` with [DCCXmlSignature](https://github.com/Vanaheimr/DCC.NET/blob/fbc2aecc809f9bcc824819d5f2ed35c2dee4ac40/DCC/Signatures/DCCXmlSignature.cs). Preserve existing factory names through a compatibility wrapper. DCC.NET handles Ed25519, Ed448 and all six RSA XML profiles directly. EdDSA keys come from DCC.Portable. |
| COSE.NET | COSE algorithms, headers, COSE_Key and AKP conversion, Sig_structure, countersignatures, MAC and encryption | Adapt [CompositeMLDsa](https://github.com/Vanaheimr/COSE.NET/blob/875a744eef57033a7215ea0b2eb8cf119eb84225/COSE/CompositeMLDsa.cs) and [CompositeMLDsaX509](https://github.com/Vanaheimr/COSE.NET/blob/875a744eef57033a7215ea0b2eb8cf119eb84225/COSE/CompositeMLDsaX509.cs) to the shared key layer. Preserve existing streaming, deterministic signing and certificate/CSR APIs. Keep COSE mappings separate from the 18-profile registry. |
| Shared TypeScript crypto module | Byte-level EdDSA, ML-DSA and composite operations | Start with the existing [COSE.TS composite functions](https://github.com/Vanaheimr/COSE.TS/blob/7d7e1861c978468a81ad270feda339716913c8f4/src/composite.ts). Add the -65 Ed25519 pair first, then the remaining 16 profiles and key codecs as required. |
| DCC.TS | XML model, exact signed XML input, reference validation, canonicalization, trust decisions and signature policy | The core accepts signing and verification interfaces. The optional crypto entry point implements them without a COSE dependency. |
| COSE.TS | COSE structures and algorithms, COSE_Key and X.509 integration | Reuse the TypeScript crypto module. Reserve a separate optional DCC/COSE integration for applications that actually exchange COSE messages. |
| Conformance suites | Independent oracles and shared vectors | Keep XML and cross-provider checks here. Put COSE envelope, header and key interoperability in [MCBORConformanceTests](https://github.com/Vanaheimr/MCBORConformanceTests). |

The shared .NET project could initially live alongside COSE.NET if it builds
without DCC, COSE or MetrologicalCBOR dependencies. Move the reusable code
once, with one-way references from both libraries. Preserve the two existing
COSE.NET API contracts before removing duplicate code. In particular,
COSE.NET supports deterministic signing and streaming, while the DCC
provider currently signs complete messages. Keep plain XML ECDSA's fixed
width encoding distinct from the DER ECDSA component of a composite.

## Original dependency proposal for DCC.TS (superseded)

Keep `@vanaheimr/dcc` free of a required `@vanaheimr/cose` dependency.
Both packages accept `@vanaheimr/metrological-cbor ^0.13.0`. The current
[DCC.TS project guidelines](https://github.com/Vanaheimr/DCC.TS/blob/master/AGENTS.md)
limit the core runtime to that dependency and require browser and Node
support. COSE 0.17.0 is ESM and brings four Noble packages for curves,
hashes, ciphers and post-quantum operations. DCC ships ESM and CommonJS.
Test both entry points and the browser build before exposing an adapter.

For immediate testing, use the published package in the conformance runner
only. For an application that needs `COSE_Sign1`, use an optional adapter
with an explicit choice of payload bytes, detached content and external AAD.
XMLDSig signs canonical SignedInfo with document references. A COSE signature
covers its own Sig_structure. Neither verification result substitutes for
the other, and a valid embedded key alone does not authenticate a signer.
