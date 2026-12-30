# DCC wire fixtures, version 1

Use [manifest.json](manifest.json) and the files it names with any implementation
of DCC 3.4.0-rc.4, D-SI 2.3.0 and the [mCBOR-DCC v1 profile](../../docs/MCBOR-DCC.md).
All paths are relative to the manifest. Each entry in `files` gives the byte
length and lowercase SHA-256 digest of one file. Read every file as bytes.
XML uses UTF-8 without a BOM. Preserve whitespace, decimal scale, prefixes,
line endings and the presence or absence of a terminal newline when comparing
output. CBOR and COSE files contain binary octets.

## Document checks

For each of the 111 `documents`, run these checks independently.

1. Parse `input` as XML. Compare the canonical DCC-XML output with `canonical`
   and the deterministic mCBOR-DCC output with `mcbor`, byte for byte.
2. Repeat both comparisons starting from `canonical`, then from `mcbor`.
   Every certificate starts with the self-described CBOR tag 55799.
3. Validate input and canonical XML against the pinned XSD. The `valid` flag
   describes schema validity. A certificate can include a failed conformity
   decision and still be valid.
4. For every entry with `signatureValid`, verify the enveloped XMLDSig using the public key in
   the Ed25519 COSE example. Compare Exclusive-C14N bytes of `SignedInfo`
   with `signedInfo` and the verification result with `signatureValid`.
   Preserve the original signature block in transport.
   Fresh XML signers can use different namespace declaration placement or
   empty tags in the signature wrapper. Compare canonicalized `SignedInfo`
   and the decoded `SignatureValue` for fresh signatures.

Start with [voltage](voltage/input.xml). The two prefix variants must produce
the same output. Other examples exercise numbers beyond JavaScript's safe
integer range, scale 28, lists, uncertainty intervals, complex quantities,
attachments, calibration curves, covariances, references, foreign namespaces
and a joint conformity decision.

## Uncertainty fixtures

These twelve inputs are frozen examples from the
[uncertainty corpus](../../suite/schema/uncertainty_suite.py). The XML and binary references
were captured from the cross-checked implementations. The
[independent tests](../../tests/test_golden.py) also inspect the decoded
CBOR kinds, ordered rows, decimal scale and optional fields directly.

| IDs | Expected semantics |
| --- | --- |
| `legacy-scalar`, `legacy-list`, `legacy-mixed` | Preserve `expandedUnc` even when its values would fit `expandedMU`. |
| `legacy-interval-scalar`, `legacy-interval-list`, `legacy-interval-mixed` | Keep `coverageInterval` and the standard uncertainty alongside both bounds. |
| `standard-mixed`, `expanded-mixed`, `interval-mixed` | Broadcast `0.100` and `0.400` independently of the three distributions, first parameters and degrees of freedom including `INF`. |
| `interval-shared`, `shared-intervalMin` | Expand a shared magnitude or lower bound while retaining each upper bound. |
| `mixed-factors` | Preserve factors 2, 3 and 4. The middle `NaN` probability in XML maps to an absent field in the second CBOR row. |

## D-SI fixtures

The 44 `dsi-` identifiers cover all [32 graph-completion cases](../dsi_paths.py)
and 12 [measurement cases](../measurements.py). Each has separate input XML,
canonical XML and deterministic mCBOR-DCC bytes. Both implementations agreed
before freezing. The source comparison and independent CBOR checks include
the following properties.

- `dsi-legacy-*` keeps ellipsoidal and rectangular regions in six positions.
  Shared regions occur once. Joint regions retain all 16 covariance cells.
  Historical region XMLLists contain a scalar covariance matrix.
- `dsi-row-spellings` preserves the deprecated row wrapper, the corrected name
  and direct legacy choices. The two list wrapper families are independent
  of the choice inside them.
- `dsi-constant-legacy` preserves `0.00500`. The correlated constants retain
  ordered quantity IDs and the distinct scales of `0.250` and `-0.10`.
- Other cases cover nested lists, inherited identifiers and overrides, hybrid
  representations, scalar and column dependencies, complex phase units and
  multi-component covariance matrices.

See the [wire profile](../../docs/MCBOR-DCC.md) for the historic keys and
[reference tests](../../tests/test_golden.py) for the independent expectations.

## DCC fixtures

The 26 `dcc-` cases freeze the [DCC graph inputs](../dcc_paths.py).
Both adapters produced identical canonical XML and mCBOR-DCC. Before
freezing, the XML was checked against its source and the pinned schema,
and cbor2 independently reproduced each deterministic encoding.
[Independent checks](../../tests/test_dcc_paths.py) cover these details.

- `dcc-localized-references` reverses the order of targets between languages.
  The compact `refs` array in `dcc-formula-domain` preserves the input link.
  The domain and codomain include 0.000 and exclude 5.000.
- `dcc-custom-xml` inherits the certificate's `si` prefix. The CBOR subtree
  retains that prefix on all three nodes without adding a default namespace.
  `dcc-empty-xml` and `dcc-empty-mathml` preserve an absent optional child.
- `dcc-rich-content` preserves the text, file, formula and following text in
  order. The attachment is exactly four octets, `00 ff 80 41`.
- `dcc-context-*` exercises four levels of measurement context. Other cases
  include instrument quantities, operators, contacts, statement metadata
  and uncertainty choices including the historic relative XMLList form.

## XMLDSig fixtures

The eleven [`xmldsig-` inputs](../xmldsig_paths.py) derive from
`signed-ed25519`. Each has identical input and canonical XML. The unsigned
voltage CBOR map gains one `xmlSignatures` array with the verbatim signature
as its sole text item. Both implementations reproduced the independently
assembled XML and CBOR before freezing.

| Suffix | Expected evidence |
| --- | --- |
| `names`, `rsa`, `dsa`, `key-extension` | Ordered key names, management data, RSA modulus and exponent, DSA fields and a foreign key element. |
| `pgp`, `spki` | Both PGP branches, repeated SPKI values and foreign elements in order. DSA, PGP and SPKI examples exercise structure only. |
| `x509`, `retrieval` | Test certificate with serial 9007199254740993, subject key identifier and signed CRL. The local `#packet` target holds the same DER certificate. |
| `objects` | Two objects, mixed text around a namespaced element and a signature property targeting `#signature`. |
| `references`, `methods` | Changed reference attributes, XPath and parameter elements. Strict wildcards use a declared D-SI element. |

The first nine reuse the original signed bytes. Their additional metadata
is outside the enveloped signature's coverage. Verify with the supplied
Ed25519 public key independently of that metadata. The last two retain the
original signature value over **changed** `SignedInfo`, so `signatureValid`
is false. Their separate `signedInfo` files record the exact modified bytes.
All eleven have `valid: true` for the XSD. No case needs network access,
XPath evaluation or certificate trust. See the [independent checks](../../tests/test_xmldsig_paths.py).

## COSE checks

Each of the five `cose` entries identifies the payload document by ID. The
`message` contains one tagged COSE_Sign (98). Its attached payload is exactly
the document's `mcbor` file. `bodyProtected`, each signer's `protected` and
`externalAAD` are hex strings representing the contents of byte strings.
The AAD is empty. The ordered `signatures` list supplies each algorithm
label and a Base64 DER SubjectPublicKeyInfo in `spki`. The composite
algorithm uses the text label defined by this project's profile.

- Verify every signature with the supplied public key. Treat `signatureValid`
  as a cryptographic result only. No identity or chain trust is implied.
- Construct each [RFC 9052 §4.4](https://www.rfc-editor.org/rfc/rfc9052.html#section-4.4)
  signing input using the original protected bytes. Encode the array
  `["Signature", bodyProtected, protected, externalAAD, payload]` with the
  last four elements as byte strings. Compare it with the corresponding
  `sigStructure` file. The dual profile contains two independent signatures
  in order. The atomic composite has one.
- Flip bit 0 of the last octet of a copy of `message`. Expect verification
  to fail under the requirement that every signature must verify.
- For Ed25519, derive the 32-byte seed as SHA-256 of the UTF-8 bytes of
  `testSeedLabel`. This public fixture key is for tests only. Sign the
  unchanged payload and compare the entire COSE message. For fresh random
  keys or randomized signing, compare the protected headers, payload and
  signing inputs and verify the resulting signatures.

## Provenance and maintenance

The corpus uses the shared synthetic [certificate](../certificate.xml),
[quantities](../quantities.json), [readings](../readings.json), a
[joint decision](../joint_conformity.py) and the minimal, charger, three-phase
power and mass examples from DCC.NET's TestAssets. The XML and mCBOR-DCC
outputs were frozen after comparison of DCC.TS and DCC.NET. The signed XML
fixture was issued by DCC.TS. Its reference digest and signature are checked
independently using lxml and cryptography.

The [reference tests](../../tests/test_golden.py) reconstruct the complete
voltage example from an independent hand-written CBOR model and a compact
XML serialization. All other documents receive independent content, schema
and deterministic CBOR checks. Python cbor2 and cryptography produced the
Ed25519, P-256, ML-DSA-65 and P-256 + ML-DSA-65 messages. DCC.TS produced
the ML-DSA-65 + ECDSA P-256 atomic composite. DCC.NET Portable verifies it.
COSE.NET and COSE.TS additionally check the four integer-label messages
and their modified counterparts.
Only the public keys are needed to verify the fixtures.

CI reads this directory without updating it. For intentional changes,
review the source and expected bytes separately, cross-check with another
implementation and record the reason in the change history. Update the
inventory and checksums explicitly. Version any incompatible change to
the manifest or encoding contract. Hashes detect drift relative to the
manifest. They do not authenticate the manifest itself.
