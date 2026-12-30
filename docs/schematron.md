# Schematron for DCC 3.4.0-rc.4

[Documentation](README.md) · [Project overview](../README.md)

CI and Nightly validate the same [608 documents](../vectors/schematron.py)
against the pinned DCC and D-SI schemas, then evaluate two Schematron
profiles with SaxonC. The [inventory](../schematron/INVENTORY.md) maps every
upstream assertion and report to the corresponding local rule.

| Profile | Checks | IDs producing findings on these inputs |
| --- | ---: | ---: |
| [Unmodified PTB dcclib](https://gitlab1.ptb.de/d-ptb/dcc/dcclib/-/blob/b72a87e31ecbd51d0504d11e3ed14ce5bcd48789/src/dcclib/validation/schema/dcc.sch) | 59 | 54 |
| [Vanaheimr DCC 3.4.0-rc.4](../schematron/dcc-3.4.0-rc.4.sch) | 98 | 97 |

The local profile is an independent project specification. It covers shared,
local and nested measurement context, references, translations, country and
language codes, dates, releases, units, uncertainty lists and token spacing.
Five upstream checks select elements absent from the rc.4 vocabulary. A
separate unit test exercises the local version guard with a missing attribute
because the XSD already rejects that input.

The [runner](../suite/schema/schematron_suite.py) checks the exact IDs, severities and number
of occurrences for each document and profile, including informational reports
and the upstream warning about expecting 3.3.0. A negative case passes when
it produces precisely the specified findings. For example, `ref-mixed` uses
`refId="meter unknown"`. The PTB rule accepts one resolved ID. The local rule
reports `REF-UNKNOWN` on the attribute.

## Metrological rules

The [350 metrology cases](../vectors/schematron_metrology.py) exercise 35
[additional project rules](../schematron/INVENTORY.md#metrological-rules).
They cover interval endpoints and coverage, uncertainty contributions,
correlations, real and complex series, covariance matrices and alternative
representations of a quantity. The validators compare finite decimal values
exactly, including scientific notation. They skip numerical comparisons
with unknown values such as `NaN`.

For example, `hybrid-si` combines 800 V with 8,000 mV. The latter is 8 V.
`HYBRID-VALUE` warns about the discrepancy because rounding can also cause
unequal values. The vectors include exact matches for all 24 SI prefixes.

## Positive semidefiniteness of covariance matrices

The 84 dedicated cases cover ordinary and compact matrices, split columns,
mixed units, rank loss and exact decimal boundaries. For example, a 3 × 3
matrix with ones on the diagonal and −0.5 everywhere else is singular and
positive semidefinite. Changing each off-diagonal entry to
−0.5000000000000000000000000001 breaks positive semidefiniteness while all
pairwise bounds still hold. The profile reports `COV-PSD` for the latter.

SaxonC, DCC.NET and DCC.TS use fraction-free elimination. A separate
[Python test](../tests/test_schematron.py) verifies the numeric expectations
by enumerating every principal minor with rational arithmetic through 8 × 8.
The [profile inventory](../schematron/INVENTORY.md#covariance-matrices) explains
when the verdict is indeterminate and produces `COV-PSD-UNKNOWN`.

## Native validation and exchange

[DCC.RS](../libs/DCC.RS/src/schematron),
[DCC.NET](https://github.com/Vanaheimr/DCC.NET/blob/fbc2aecc809f9bcc824819d5f2ed35c2dee4ac40/DCC/Schemas/DCCSchematron.cs) and
[DCC.TS](https://github.com/Vanaheimr/DCC.TS/blob/0c3127bfddc5b6d77fc390a0da9e8f4e4aa401b6/src/schemas/schematron.ts) implement the fixed Vanaheimr
profile offline. The suite compares all three libraries' embedded sources with
the reviewed `.sch` file. SaxonC independently evaluates that file. For
every case the native result must agree on validity and every occurrence
of each rule ID, role, namespace-qualified XPath and message. Diagnostic
order is immaterial. XSD validity and the semantic verdict stay separate.

| Input | .NET, Rust and Node | Chromium, Firefox and WebKit, each |
| --- | ---: | ---: |
| 608 XML documents | 5,472 | 3,040 |
| 139 typed certificate exchanges | 1,251 | 695 |
| 7 invalid interval models in .NET and Rust | 28 | — |
| TypeScript parser rejection on original, .NET and Rust output | 21 | 21 |
| **Total checks** | **6,772** | **3,756** |

Each library validates the original XML and both peers' output.
For raw XML, canonical comparison also checks that the exchange preserves
content, including whitespace inside lists. Rust forwards the exact source
after native Schematron evaluation. This path permits unresolved IDREFs so
the profile can report `REF-UNKNOWN` independently of the XSD validator.
The typed cases cover measurement
context at shared, result, nested list and quantity level. They call
`ValidateSchematron()` and `validateSchematron()` on parsed certificates.
Rust evaluates the canonical serialization of its typed model. Its
`Document::validate_schematron()` method checks the original source.
SaxonC rechecks their serialized models because a model can normalize XML.
Each browser validates the originals and both native exports, then sends
its own serialization back to .NET and Rust.

Seven additional typed inputs have reversed bounds or exclude an equal
endpoint. DCC.NET and DCC.RS represent them and report the error via Schematron.
DCC.TS rejects them with `ERR_DSI_QUANTITY_INVALID` before serialization.
The suite checks these rejections separately. All six directions of the raw
XML exchange still run for all seven.

After building the adapters and installing the Playwright engines, run

```sh
python conformance.py --suite schematron --strict --export
node runners/browser.mjs --schematron
python conformance.py --suite schematron --case met-psd-1-positive-determinant --strict --export
node runners/browser.mjs --schematron
```

Each export replaces `results/schematron/` with the selected XML inputs
and .NET and Rust exchanges. The browser runner writes `results/browser.json`.
In `results/report.json`, `schematron.cases` contains expected findings and
actual SVRL diagnostics with locations and messages. The `interop` field
reports passed and expected comparisons by exchange path. The `counts` and
`ruleCounts` fields show occurrences and profile sizes. The comparison
`differencesBeyondVersion` lists documents with differing ID or severity
counts after excluding the version check from this statistic alone.
With the reviewed PTB revision, 293 documents differ. Under the local
profile, 274 have only informational findings, 71 have warnings without
errors and 255 have at least one expected error. The `metrology` field
tracks case and rule coverage and expected interval rejections.
