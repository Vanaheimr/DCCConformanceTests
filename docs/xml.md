# XML exchange and D-SI uncertainty

[Documentation](README.md) · [Project overview](../README.md)

## Shared vectors

The [shared certificate](../vectors/certificate.xml) contains a bilingual report,
a meter with an XML ID and a leap-day calibration. DCC.NET and DCC.TS receive the
same XML. The suite compares the core administrative metadata (country,
languages, dates, location, software, items, responsible persons), result
counts per group, attachments (`byteData`) and full typed quantity models
(scalar reals with uncertainties, intervals, complex numbers, constants, lists,
hybrids, `noQuantity`, `charsXMLList`, and `refId` links) from each native
model with the input XML.
The minimal examples from both upstream libraries remain separate test cases.

- [Scalar readings](../vectors/readings.json) include signed values, SI prefixes,
  a number beyond JavaScript's safe integer range and a scale of 28.
  Both implementations encode the parsed readings as Metrological CBOR
  tag 44252. Each must match the [fixed bytes](../vectors/mcbor.json), and each
  decodes the other's output back to the exact decimal string and unit.
  These bytes were captured from agreeing encoders. They are regression
  fixtures, not a normative PTB specification.
- [Quantity fragments](../vectors/quantities.json) cover Cartesian and polar
  complex numbers, uncertainty, intervals, constants, lists and hybrid quantities.
- [Generated cases](../vectors/__init__.py) include multiple results, references,
  attachments, language codes, namespace aliases, dates and coverage limits.
  Cases prefixed with `lexical-` check XSD acceptance only, including NaN
  and numbers outside the common decimal range.

Every schema-valid writer output passes through both other readers and their
serializers. The comparison preserves sequence order, namespace URIs, attributes
and leaf text. It ignores indentation, namespace prefixes, comments and
`xsi:schemaLocation`. Children of `administrativeData` may be reordered
under the schema's `xs:all` rule.

## D-SI uncertainty round trips

The [uncertainty suite](../suite/schema/uncertainty_suite.py) reads expected measurement fields
from the original XML before either library sees it. Both libraries could
otherwise agree on identical bytes after losing the same field. The suite
checks the 3.4.0-rc.4 profile with 23 positive and 12 negative documents.

- Preserve the deprecated D-SI choices `expandedUnc` and `coverageInterval` and
  their `XMLList` forms. The [binary kinds](MCBOR-DCC.md) distinguish them from
  modern uncertainties. Older readers need an update to decode these two kinds.
- Check every column independently, including both distribution parameters
  and degrees of freedom. A single token applies to every row. Otherwise the
  column must have one token per reading. Compare expanded values in order,
  retaining decimal scale. The spelling of shared columns can change.
  The cases cover finite decimal magnitudes and factors. The models reject
  `NaN` for those two fields. The suite also exercises `NaN` for probability
  and `NaN` and `INF` for degrees of freedom.
- Validate the original, rewritten, canonical and cross-decoded XML. Compare
  both encoders and all four mCBOR-DCC writer/reader combinations. Sign the
  original and rewritten XML separately and verify each with the peer library.
- Require the expected `MU-COUNT` or `MU-PARAMETERS` finding on XSD-valid
  length mismatches and reject them during parsing and encoding.

CI and Nightly run these checks and replay the exported cases in Chromium,
Firefox and WebKit. After the build, run just this group with

```sh
python conformance.py --suite uncertainty --strict --export
node runners/browser.mjs --uncertainty
```
