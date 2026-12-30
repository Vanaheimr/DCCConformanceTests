# Verification and resource limits

[Documentation](README.md) · [Project overview](../README.md)

## Independent document verdicts

[Verification cases](../suite/crypto/verification_suite.py) compare 12 fields of each native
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
against tolerances still requires a separate [decision rule](metrology.md#conformity-statements-in-complete-certificates).
Key trust comes from caller-provisioned keys. No certificate path is built.

Both CI and Nightly include these checks. To run just this group after building

```sh
python conformance.py --suite verification --strict --export
node runners/browser.mjs --verification
```

## Resource limits

The [resource suite](../suite/resource_suite.py) runs 260 cases in CI and Nightly.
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
