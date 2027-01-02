# XML signatures

[Documentation](README.md) · [Project overview](../README.md)

- [Private key exchange](#private-key-exchange)
- [HashML-DSA](#hashml-dsa)
- [SLH-DSA providers](#slh-dsa-providers)
- [HashSLH-DSA](#hashslh-dsa)
- [Atomic Composite ML-DSA](#atomic-composite-ml-dsa)

[Signature tests](../suite/crypto/signatures.py) exchange signed certificates in both directions.
[DCC.NET](../runners/net/SignatureTests.cs) uses its XMLDSig API for ECDSA,
Ed25519, Ed448, all six RSA profiles, ML-DSA, HashML-DSA, SLH-DSA and
HashSLH-DSA. `DCC.Portable` supplies EdDSA keys. DCC.NET signs and verifies
both components of dual signatures, including EdDSA with ML-DSA.
[DCC.TS](../runners/dcc-signatures.mjs) exercises the public XMLDSig API and
the optional `@vanaheimr/dcc/crypto` entry point. The separate
[DCC.TS+Node adapter](../runners/signatures.mts) uses the DCC.TS certificate
model and validator, xml-crypto for exclusive canonicalization and
[Node crypto](https://nodejs.org/api/crypto.html) for signing and verification.
[DCC.RS](../runners/rust/src/signatures.rs) uses its own XMLDSig API and
[COSE.RS](https://github.com/Vanaheimr/COSE.RS) for signed mCBOR-DCC.
The Rust checks assert integrity and key trust separately.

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
DCC.NET, DCC.TS, DCC.RS and DCC.TS+Node each sign and verify every selected RSA
profile, giving 16 intact XML paths per profile. DCC.NET reads both
`RSAKeyValue` and `DEREncodedKeyValue`. For embedded-key checks across all
four readers, the suite also encodes the .NET public key as SPKI in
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

With .NET ML-DSA available, four XML writers produce one document each, plus
12 documents signed by ordered pairs of different writers. Four readers check
all 16 outputs for 64 paths per pair. For `COSE_Sign`, DCC.NET, DCC.TS and
DCC.RS each verify nine outputs, including all six orders of cross-signing.
The 18 RSA pairs therefore add 1,152 intact XML paths and 486 intact COSE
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
`results/signatures/`.

## Offline X.509 certificate paths

After `python build.py`, run `python -m tools.certificate_paths`. This separate
CI and Nightly check creates an ephemeral CA and intermediate issuer. DCC.NET,
DCC.TS and DCC.RS each sign the same input as XMLDSig and attached COSE.
Only public enrolment keys, certificates and signed documents cross process
boundaries. Python checks independent verdicts and computes SHA-256 fingerprints
from the original DER. The native readers and Wasm replay every case.
`results/certificate-paths.json` supplies the [browser tests](browsers.md#rust-webassembly).

The matrix includes P-256 and RSA signing keys, mixed and authenticated
co-signatures, a second configured root, an embedded root without independent
trust, missing, reordered, duplicate and damaged intermediates, CA roles,
key usage, path length, validity windows and changed signatures or content.
Failures in a certificate path can leave signature integrity intact.
Authentication requires a valid signature and a trusted path for **each** signer.
XSD, Schematron and metrological verdicts remain separate.

Supply at most 16 independent DER CA certificates and a Unix time in seconds.
The chain carries at most eight certificates, leaf first, up to 64 KiB each.
XMLDSig verifies possession of the leaf key. This profile leaves `KeyInfo`
outside the signed reference, so it does not bind the exact certificate bytes.
COSE binds either the protected `x5chain` or the leaf through protected `x5t`.
An included root never supplies trust by itself. Path evidence includes the
verification instant and the selected anchor's fingerprint. No issuer download,
revocation or trusted timestamp service is used. A historical evaluation time
does not establish the signing time or long-term validity.

## Private key exchange

For timings of key generation, PKCS#8 export and import, signing and verification,
see the [signature benchmarks](benchmarks.md#signature-benchmarks).

The native DCC.RS, DCC.NET and Node.js DCC.TS runners exchange fresh,
encrypted PKCS#8 keys in all six directions. The importer signs the same
certificate twice with the imported key, once as XMLDSig and once as
`COSE_Sign` over mCBOR-DCC. The exporter must verify both proofs using
the original public SPKI.

- For XML, the suite checks XSD validity, signature count and certificate
  content against the unsigned source.
- For COSE, it checks tag 98, deterministic encoding, the protected
  [algorithm](MCBOR-DCC.md#62-algorithm-identifiers-alg-protected-header-label-1),
  the embedded SPKI and the exact payload bytes against the
  [voltage fixture](../vectors/golden/voltage/). The authenticated result
  must reproduce the canonical XML without XML signatures. With embedded
  keys alone, the signature must be valid and remain unauthenticated.
- Changing the reading from `800.00` to `800.01` or changing a byte of
  either COSE signature must invalidate the proof.

Both sides must produce identical public SPKI. To compare plaintext PKCS#8
DER without sending it over the pipe, each runner computes an HMAC-SHA256
tag using a random comparison key per export. The only permitted encoding
difference applies to the private RSA exponent on Windows.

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
| Dual hybrid | 2 | 35 | Two separate keys in the indicated signing order |

With platform ML-DSA available, CI checks 126 directed paths for 19 single
profiles and two dual orders. Nightly covers 59 single profiles and 35
dual profiles. That gives 564 paths plus four for each profile with a
second .NET provider. The report counts successful XMLDSig and COSE proofs
per profile under `privateKeyXmlPaths` and `privateKeyCosePaths`.
`privateKeyPaths` counts a path only when both proofs succeed for the same
profile, exporter and importer. Both runs include these checks in
`--suite signatures`. To run just the exchange or replay one profile, use

```sh
python conformance.py --suite private-keys --strict --require-pq
python conformance.py --suite private-keys --extended --strict --require-pq
python conformance.py --suite private-keys --extended --profile p256+ml-dsa-65
```

The exporter requires `RequireAllPresentValid` for classical signatures,
`RequirePostQuantum` for pure and prehashed PQ signatures and `RequireHybrid`
for composites and dual signatures. For dual profiles the importer signs
with each imported key. XML uses the co-signing transform. COSE requires
identical body headers and payload bytes. The suite combines the original
signature blocks verbatim in profile order and pins both original public
keys. It reuses component proofs across profiles. Each COSE signer must
also pass individually under `RequireAllPresentValid` and fail on its own
under `RequireHybrid`.

Every importer must reject wrong passwords and truncated encrypted DER.
The suite also switches curves, parameter sets and composite identifiers.
RSA hash and padding variants deliberately share a key identifier.

- ECDSA, EdDSA, all six RSA profiles and pure ML-DSA use the DCC.NET XML and COSE APIs. For ECDSA,
  the runner encrypts the DER from `ExportPkcs8PrivateKey()` with
  `Pkcs8PrivateKeyInfo.Encrypt`. The direct Windows CNG encrypted export
  adds a KeyUsage attribute and repeats the curve inside ECPrivateKey.
  The pinned DCC.TS importer rejects that encoding.
- For Ed25519 and Ed448, the runner uses `DCCPortableEdDsa` for RFC 8410
  key material and `Pkcs8PrivateKeyInfo` for encrypted PEM transport.

On Windows, [CNG can export a different representation of the RSA private exponent](https://learn.microsoft.com/en-us/windows/win32/api/bcrypt/ns-bcrypt-bcrypt_rsakey_blob#remarks).
For standalone and composite RSA keys imported from DCC.TS or DCC.RS, the runner
checks the original PKCS#8 input tag, the algorithm identifier, every
other PKCS#1 field and the ML-DSA seed when present. The entire RSA encoding
must match an independent export by the Windows RSA provider. The report
records these cases as `rsa-exponent-normalized`. Public key equality and
successful signature verification remain mandatory.

The harness passes encrypted keys, random Unicode passwords and comparison
data through local process pipes. Reports and `--export` artifacts omit them.
The test uses PBES2 with AES-256-CBC and PBKDF2-HMAC-SHA256. Its low iteration
count (1,000) is for ephemeral test keys only.

## Encrypted browser exchange

After building both libraries and installing the [browsers](browsers.md),
run `python -m tools.browser_crypto`. Each engine runs both directions
of the native profile matrix above within a dedicated local worker.
CI covers 21 profiles × 3 engines × 2 directions = 126 exchanges. Nightly
uses `--extended` for 94 × 3 × 2 = 564. No conformance export is needed.

- The exporter generates new keys and saves their public SPKIs before
  exporting encrypted PEM with independent random Unicode passwords.
  Each disposable test key uses 1,000 PBKDF2 iterations. Application
  defaults remain 600,000. The Rust binding requires `Signer.generateExportable`.
- The other implementation imports each key, reproduces its exact SPKI
  and signs the voltage certificate with the same imported key or ordered
  pair in both formats. The original exporter verifies both signatures
  under the profile policy with the saved pins. Embedded keys alone must
  give valid integrity without authentication.
- Both importers must reject wrong passwords, truncated DER inside intact
  PEM and incompatible profile identifiers. RSA uses a different family
  because its padding and hash profiles share the key identifier.
  Changing the signed measurement or the final COSE signature must
  invalidate integrity.
- Python checks the last public proofs against the XSD, unsigned source,
  frozen mCBOR bytes, algorithms and SPKIs. Native Rust must independently
  authenticate each proof. The exchange compares public SPKI and proof
  of possession. Plaintext private DER never crosses the Wasm API.
- The worker releases key handles after each cycle. Only public proofs,
  timing data and fixed diagnostics leave the worker. Reports omit the
  documents and keys. No password, PEM or private key enters Playwright.

See [timing and replay options](benchmarks.md#browser-signature-benchmarks).

## HashML-DSA

The three prehash profiles use the [NIST CSOR identifiers](https://csrc.nist.gov/projects/computer-security-objects-register/algorithm-registration)
for signatures and public keys. The DCC.NET/DCC.TS XML binding represents
the OID as a `urn:oid:` SignatureMethod. HashML-DSA signs canonical SignedInfo
with SHA-512 and an empty context. The XML reference digest is computed separately.

| Profile | OID suffix under `2.16.840.1.101.3.4.3` | Raw public key (bytes) | Signature (bytes) |
| --- | ---: | ---: | ---: |
| `hash-ml-dsa-44-with-sha512` | 32 | 1312 | 2420 |
| `hash-ml-dsa-65-with-sha512` | 33 | 1952 | 3309 |
| `hash-ml-dsa-87-with-sha512` | 34 | 2592 | 4627 |

CI exchanges all three profiles between DCC.RS, DCC.TS and DCC.NET (27 paths).
Nightly runs both `dotnet` and `portable` where available (48 paths).
The portable provider uses Bouncy Castle. The independent `node:crypto`
adapter does not implement HashML-DSA. See `hashMlProviders` in the report.

Each reader checks [three public test vectors](../vectors/hash-ml-dsa.json)
from [NIST ACVP sigGen](https://github.com/usnistgov/ACVP-Server/tree/c719d09ba78c58c8a2083f0967c23fafb2e088bc/gen-val/json-files/ML-DSA-sigGen-FIPS204)
with and without the required context. XML mutations include a pure ML-DSA
key identifier and a different HashML-DSA parameter set. Public keys are exchanged
as standalone DER SubjectPublicKeyInfo with absent parameters. PKIX use is
excluded by [RFC 9881 §8.3](https://www.rfc-editor.org/rfc/rfc9881.html#section-8.3).
Replay a single profile with
`python conformance.py --extended --profile hash-ml-dsa-65-with-sha512`.

## SLH-DSA providers

CI checks SHA2-128f with the platform provider when available and
[DCC.NET-Portable](https://github.com/Vanaheimr/DCC.NET/blob/fbc2aecc809f9bcc824819d5f2ed35c2dee4ac40/DCC.Portable/DCCSlhDsaKey.cs) otherwise.
Nightly runs Bouncy Castle for all twelve pure SLH-DSA profiles and adds
the .NET platform provider wherever supported. Each writer exchanges the
original XML and SPKI with every reader, including DCC.RS, DCC.TS and DCC.TS+Node.
Tests cover trusted keys, embedded keys, changed measurements, incorrect
keys, corrupted signatures and the post-quantum and hybrid policies.

| Nightly .NET providers | Writers × readers per profile | Paths across 12 profiles |
| --- | ---: | ---: |
| `portable` | 4 × 4 | 192 |
| `dotnet` and `portable` | 5 × 5 | 300 |

The report records the selected providers under `slhProviders`. Replay a
single profile with `python conformance.py --extended --profile slh-dsa-shake-256s`.

## HashSLH-DSA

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

CI and Nightly verify [twelve public NIST vectors](../vectors/hash-slh-dsa.json)
with the supplied context and reject each signature when the context is omitted.
The file retains the source revision, group and case IDs from
[ACVP sigGen](https://github.com/usnistgov/ACVP-Server/tree/c719d09ba78c58c8a2083f0967c23fafb2e088bc/gen-val/json-files/SLH-DSA-sigGen-FIPS205).
Binary fields are Base64. No private keys are included.

Nightly exchanges XML between DCC.RS, DCC.TS and DCC.NET Portable (108 intact paths)
and includes the .NET platform provider where available (192 intact paths).
The report lists these providers under `hashSlhProviders`.
The independent `node:crypto` adapter only participates in pure SLH-DSA.
Mutations include a pure SLH-DSA OID in the embedded key and a changed
SignatureMethod. Replay one profile with
`python conformance.py --extended --profile hash-slh-dsa-shake-128f-with-shake128`.

## Atomic Composite ML-DSA

The [composite suite](../suite/crypto/composite.py) checks one XMLDSig `Signature`, one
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

CI pairs DCC.RS, DCC.TS and [DCC.TS+Node](../runners/composite.mts) with one available .NET
provider per profile for 64 paths. Nightly (`--extended`) runs every available writer
against every available reader, including self-verification. Each reader
checks hybrid and post-quantum policies, changed measurements, wrong keys
and corrupt or missing signature components.

| Nightly participants per profile | Intact XML paths |
| --- | ---: |
| DCC.RS, DCC.TS, DCC.TS+Node and DCC.NET-Portable (no platform ML-DSA) | 16 |
| Those four plus DCC.NET-Adapter | 25 |
| All five plus DCC.NET with built-in CompositeMLDsa | 36 |

The report lists the selected .NET providers in `compositeProviders` as an
array per XML profile.

- `dotnet` uses [DCC.NET](../runners/net/CompositeFixtures.cs) with the built-in
  `CompositeMLDsa` API and checks trusted and embedded keys. CI prefers this
  provider whenever `CompositeMLDsa.IsAlgorithmSupported` is true.
- `portable` uses [DCC.NET-Portable](https://github.com/Vanaheimr/DCC.NET/tree/fbc2aecc809f9bcc824819d5f2ed35c2dee4ac40/DCC.Portable) with Bouncy Castle
  ML-DSA through the same DCC.NET XML signing and verification API. Nightly
  requires this provider on all 18 profiles, including embedded key checks.
- `adapter` uses the [independent test implementation](../runners/net/PortableComposite.cs)
  with .NET ML-DSA and RSA and Bouncy Castle for EC, EdDSA and SHAKE.
  Nightly runs it on all 18 profiles, including those supported by `dotnet`.

Provider selection precedes signing. Failures never trigger a fallback.
With .NET ML-DSA available, Nightly expects 450 paths plus eleven per profile
supported by `dotnet`. Four supported profiles give 494 paths and 13 give 593.

Before signing, each DCC.NET composite writer exports and imports its
ephemeral private key in RFC 10073 raw format, then returns it to the
original provider through encrypted PKCS#8. The intermediate provider is
the other DCC.NET implementation where available. Each
`private-key-roundtrip` check compares the algorithm and public SPKI.
Readers verify the resulting XML against the original public key.
DCC.TS also signs with an encrypted PKCS#8 reimport after comparing SPKIs.

The separate [private key exchange](#private-key-exchange)
tests cover all six directions among the three libraries. The exporter
requires `RequireHybrid` for both XMLDSig and COSE. CI checks 24 paths
for the four core composites. Nightly checks 108 paths with `portable`
and four more per supported `dotnet` profile. The independent adapters
only participate in public-key and signature tests. Run all 18 profiles
with `python conformance.py --suite composite --extended`.

Both CI and Nightly also verify **all 18** [public reference cases](../vectors/rfc10073.json)
from [RFC 10073 Appendix E](https://www.rfc-editor.org/rfc/rfc10073.html#appendix-E)
with empty, supplied and mismatched contexts. The data contains only the
message, context, public keys and signatures. The [registry](../runners/composite.json)
maps each XML algorithm suffix to the final arc of its OID under
`1.3.6.1.5.5.7.6` and the case-sensitive label following `COMPSIG-`.
