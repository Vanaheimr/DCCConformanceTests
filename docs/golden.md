# Golden vectors and byte comparisons

[Documentation](README.md) · [Project overview](../README.md)

The [language-neutral corpus](../vectors/golden/README.md) contains 111 complete
certificates, five COSE messages and their exact signing inputs. Its
[versioned manifest](../vectors/golden/manifest.json) records file sizes,
SHA-256 digests, public keys and expected outcomes. CI reads these files
without regenerating them. They describe the project's
[canonical XML and mCBOR-DCC profile](MCBOR-DCC.md).

Both DCC libraries read each original XML, canonical XML and binary file
and reproduce **both** expected output files. The [differential checks](../suite/crypto/mcbor_suite.py)
also compare both writers directly across 54 documents in CI and 116 in
Nightly. Each reader re-encodes the other writer's canonical XML and binary
output. Mismatches identify the first differing byte, the lengths and a
short excerpt from each side. CBOR diagnostics include the reference path
when available.

The signed examples cover Ed25519, ES256, ML-DSA-65, dual ES256 + ML-DSA-65
and the atomic ML-DSA-65 + ECDSA P-256 composite. COSE.NET and COSE.TS
also verify the four integer-label examples and reject modified copies.
The [reference checks](../suite/golden.py) compare the attached payload, protected
headers and reconstructed [COSE signing inputs](https://www.rfc-editor.org/rfc/rfc9052.html#section-4.4)
for fresh multi-writer profiles, including sequential co-signing. Fresh
keys and randomized signatures may differ. The public Ed25519 fixture
reproduces the entire COSE message, XMLDSig canonical `SignedInfo` and
signature bytes. Chromium, Firefox and WebKit each run 690 fixture checks.

After [building the adapters](running.md#run-locally) and installing Playwright browsers,
run the focused checks from the repository root.

```sh
python conformance.py --suite golden --extended --strict --export
node runners/browser.mjs --golden
```

The default and unfiltered `--suite mcbor` runs include the same fixtures
and compare fresh signatures across the selected provider matrix.
