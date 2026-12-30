# Implementations and scope

[Documentation](README.md) · [Project overview](../README.md)

## What runs

| Implementation | Role |
| --- | --- |
| [DCC.NET](https://github.com/Vanaheimr/DCC.NET) | Validate, round-trip, sign and verify DCC-XML and binary `mCBOR-DCC (v1)` (`COSE_Sign` Tag `98`) |
| [DCC.TS](https://github.com/Vanaheimr/DCC.TS) | Validate, round-trip, sign and verify DCC-XML and binary `mCBOR-DCC (v1)` (`COSE_Sign` Tag `98`) in Node and browsers |
| [DCC.RS](https://github.com/Vanaheimr/DCC.RS) | [Scalar XML and binary measurements, first-order GUM](#rust-interoperability) |
| [PTB dcclib](https://gitlab1.ptb.de/d-ptb/dcc/dcclib) | Validate inputs and serialized documents against the PTB XSD using lxml, with an additional lexical check for Base64 attachments |
| [PTB dcc-js](https://gitlab1.ptb.de/d-ptb/dcc/development/dcc-js) | Exchange valid certificates with both Vanaheimr libraries, retrying two known namespace failures with equivalent prefixes |

[MetrologicalCBOR.NET](https://github.com/Vanaheimr/MetrologicalCBOR.NET) is a build dependency of DCC.NET.
The runners also exchange `COSE_Sign` envelopes with [COSE.NET](../libs/COSE.NET)
and [@vanaheimr/cose](https://www.npmjs.com/package/@vanaheimr/cose).
DCC.NET implements the envelope independently of COSE.NET. DCC.TS 0.6.0
uses COSE.TS 0.21.0 directly, so the standalone COSE.TS 0.17.0 runner
checks compatibility across versions. See the [crypto API comparison](CRYPTO.md).

The suite compares both bundled DCC schemas with the independent PTB checkout and
checks that the bundled D-SI and XMLDSig schemas agree across libraries. Validation
uses local imports. No certificate is sent to a service.

## Rust interoperability

The [native Rust adapter](../runners/rust) joins the default CI and Nightly runs.
Use `python conformance.py --suite rust --strict` to run it separately.
Add `--export` to save the adapter inputs in `results/rust.json`.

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
  `node runners/browser.mjs --readings` to replay the scalar vectors.
- The [GUM reference](../vectors/gum.py) supplies 34 models, including 17 invalid
  inputs. `--extended` adds 26 Gram matrices. Checks cover scalar and joint
  propagation, exact variances and signed cross-covariances.

This first Rust profile reads a subset of DCC 3.4.0-rc.4. Full XSD validation
is performed by dcclib. Whole-document mCBOR-DCC, signatures and browser
execution remain outside the Rust profile.

## Other readers considered

[Awazira.PDF](https://awazira.com/products/pdf/docs/industrial/conformity)
documents a DCC 3.4.0 reader. Its handling of the exact release candidate
needs verification before adding it. The published examples for
[Siemens PyDCC](https://github.com/siemens/pydcc) and
[MZW-DCC](https://github.com/Zwernemann/MZW-DCC) do not establish support
for this baseline. None of these candidates contributes to the verdicts.
