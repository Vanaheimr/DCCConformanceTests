# DCC 3.4.0-rc.4 Schematron compatibility inventory

All 59 assertions and reports in [PTB dcclib 14cb81a](https://gitlab1.ptb.de/d-ptb/dcc/dcclib/-/blob/14cb81a8cc5052d19574ae48f73db3c8a70562c6/src/dcclib/validation/schema/dcc.sch)
are numbered in document order. The original source has 14 patterns, 47 rule
contexts, 41 error checks, 6 warnings and 12 information reports. The identifiers
below are assigned by this suite. None are official PTB identifiers.

The [local profile](dcc-3.4.0-rc.4.sch) targets [DCC rc.4](../libs/xsd-dcc/dcc.xsd)
and [D-SI 2.3.0](../libs/DCC.NET/DCC/Schemas/v3.4.0/SI_Format.xsd).
"Keep" preserves the intent, "adapt" changes scope or diagnostics, "extend"
includes more encodings, "fix" addresses a counterexample and "replace"
changes the decision. Upstream roles are retained except for VERSION and REL-RATIO.
The runner checks the source fingerprint and report mapping before comparison.

| PTB check | Line | Upstream role | Local ID | Decision | Review |
| --- | ---: | --- | --- | --- | --- |
| PTB-01 | 17 | information | METHOD-GLOBAL | extend | Include declarations on the shared measurementResults container. |
| PTB-02 | 23 | information | METHOD-LIST | keep | List declarations apply to member quantities outside metadata. |
| PTB-03 | 27 | error | METHOD-LIST-MISSING | extend | Include shared declarations and outer lists. Check every direct quantity. |
| PTB-04 | 34 | information | METHOD-LOCAL | keep | A result may declare context on an individual quantity. |
| PTB-05 | 38 | error | METHOD-MISSING | extend | Respect shared declarations on measurementResults. |
| PTB-06 | 45 | information | METHOD-ITEM | keep | Individual list items may carry their own declaration. |
| PTB-07 | 59 | information | SOFTWARE-GLOBAL | extend | Include declarations on the shared measurementResults container. |
| PTB-08 | 65 | information | SOFTWARE-LIST | keep | List declarations apply to member quantities outside metadata. |
| PTB-09 | 69 | warning | SOFTWARE-LIST-MISSING | extend | Include shared declarations and outer lists. Check every direct quantity. |
| PTB-10 | 76 | information | SOFTWARE-LOCAL | keep | A result may declare context on an individual quantity. |
| PTB-11 | 80 | warning | SOFTWARE-MISSING | extend | Respect shared declarations on measurementResults. |
| PTB-12 | 86 | information | SOFTWARE-ITEM | keep | Individual list items may carry their own declaration. |
| PTB-13 | 100 | information | CONDITION-GLOBAL | extend | Include declarations on the shared measurementResults container. |
| PTB-14 | 106 | information | CONDITION-LIST | keep | List declarations apply to member quantities outside metadata. |
| PTB-15 | 110 | error | CONDITION-LIST-MISSING | extend | Include shared declarations and outer lists. Check every direct quantity. |
| PTB-16 | 117 | information | CONDITION-LOCAL | keep | A result may declare context on an individual quantity. |
| PTB-17 | 121 | error | CONDITION-MISSING | extend | Respect shared declarations on measurementResults. |
| PTB-18 | 128 | information | CONDITION-ITEM | keep | Individual list items may carry their own declaration. |
| PTB-19 | 140 | warning | VERSION | replace | The XSD fixes 3.4.0-rc.4. A mismatch is a profile error. PTB expects 3.3.0. |
| PTB-20 | 156 | warning | ID-UNUSED | adapt | Limit the advisory to DCC IDs and tokenize XML whitespace. |
| PTB-21 | 163 | error | REF-UNKNOWN | fix | Every token must resolve. The upstream existential test accepts one valid token. |
| PTB-22 | 179 | error | LANG-UNKNOWN | keep | Check content language against declarations in coreData. |
| PTB-23 | 188 | error | LANG-INCOMPLETE | fix | Compare language sets, so equal counts cannot conceal a missing language. |
| PTB-24 | 194 | error | LANG-REPEATED | keep | Translation languages must be unique within their parent. |
| PTB-25 | 202 | warning | LANG-ABSENT | keep | Retain the upstream recommendation and its exceptions for names, further and referral. |
| PTB-26 | 217 | error | DATE-ORDER | keep | Use typed dates. An equal end date is allowed. |
| PTB-27 | 230 | error | RELEASE | keep | Retain the PTB release convention as a profile check. The XSD requires only nonempty text. |
| PTB-28 | 247 | error | LANG-USED | adapt | Use alpha-2 token membership rather than substring search. |
| PTB-29 | 254 | error | LANG-MANDATORY | adapt | Apply the same fixed language catalogue to mandatory languages. |
| PTB-30 | 264 | error | COUNTRY | fix | Use all 249 alpha-2 countries and territories, including AF, AL, AS, AX and DZ. |
| PTB-31 | 287 | error | REL-LIST-BASE | adapt | Only the deprecated relative vector needs a corresponding expanded vector. Accept both D-SI encodings. |
| PTB-32 | 292 | error | REL-BASE | fix | Match relativeUncertaintySingle instead of a nonexistent nested relativeUncertainty. |
| PTB-33 | 298 | error | REL-SCALAR | adapt | Check both deprecated and current scalar forms against si:real. |
| PTB-34 | 303 | error | REL-LIST | adapt | Check both relative vector forms against si:realListXMLList. |
| PTB-35 | 309 | error | REL-RATIO | replace | Advisory on comparable legacy decimal scalars. Use absolute value and unit scaling. Zero produces a warning. |
| PTB-36 | 321 | error | REL-COUNT | extend | Check both relative vector encodings for a shared value or one per row. |
| PTB-37 | 334 | error | MU-COUNT | extend | Include current standard, expanded and interval values alongside deprecated encodings. |
| PTB-38 | 348 | error | UNIT-SCALAR | adapt | Require a nonempty unit without whitespace. |
| PTB-39 | 354 | error | UNIT-COUNT | adapt | Count normalized tokens when a sibling valueXMLList defines the length. |
| PTB-40 | 362 | warning | UNIT-REPEATED | fix | Only warn if all units coincide. The original membership test compares each unit to its own list. |
| PTB-41 | 376 | error | UNIT-UNDECLARED | keep | Hybrid real units beginning with a vertical bar need a matching statement. |
| PTB-42 | 383 | error | UNIT-DEFINITION | keep | Require the corresponding definition within the same parent. The XSD fixes order. |
| PTB-43 | 390 | error | UNIT-NAME | keep | Require a corresponding unit within the same parent. |
| PTB-44 | 404 | error | LANG-DUPLICATE | adapt | Report each repeated declaration once after the first occurrence. |
| PTB-45 | 419 | error | SPACE-VALUES | adapt | Single-space format for si:valueXMLList. |
| PTB-46 | 426 | error | SPACE-UNITS | adapt | Single-space format for si:unitXMLList. |
| PTB-47 | 433 | error | SPACE-LABELS | adapt | Single-space format for si:labelXMLList. |
| PTB-48 | 440 | error | SPACE-DATES | adapt | Single-space format for si:dateTimeXMLList. |
| PTB-49 | 447 | error | SPACE-EXPANDED | extend | Single-space format for si:uncertaintyXMLList and si:valueExpandedMUXMLList. |
| PTB-50 | 454 | error | SPACE-FACTOR | adapt | Single-space format for si:coverageFactorXMLList. |
| PTB-51 | 461 | error | SPACE-PROBABILITY | adapt | Single-space format for si:coverageProbabilityXMLList. |
| PTB-52 | 468 | error | SPACE-DISTRIBUTION | adapt | Single-space format for si:distributionXMLList. |
| PTB-53 | 475 | error | SPACE-STANDARD | extend | Single-space format for si:standardUncXMLList and si:valueStandardMUXMLList. |
| PTB-54 | 482 | error | SPACE-MIN | adapt | Single-space format for si:intervalMinXMLList. |
| PTB-55 | 489 | error | SPACE-MAX | adapt | Single-space format for si:intervalMaxXMLList. |
| PTB-56 | 496 | error | SPACE-DCC-DATES | fix | Target the element instead of its XSD type. Single-space format for dcc:dateTimeXMLList. |
| PTB-57 | 503 | error | SPACE-STATUS | fix | Target the element instead of its XSD type. Single-space format for dcc:conformityXMLList. |
| PTB-58 | 510 | error | SPACE-REFTYPE | adapt | Single-space format for dcc:*/@refType. |
| PTB-59 | 517 | error | SPACE-REFID | adapt | Single-space format for dcc:*/@refId. |

Four additional local errors cover nonnegative relative uncertainty magnitudes
(`REL-SIGN`), relative parameter counts (`REL-PARAMETERS`), univariate
parameter counts (`MU-PARAMETERS`) and relative vector spacing (`SPACE-RELATIVE`).

## Coverage boundaries

The [runner](../schematron_suite.py) requires findings for all 54 reachable
upstream IDs and 62 local IDs on the complete [vector set](../vectors/schematron.py).
These totals count distinct failed assertions and successful reports.

- PTB-32, PTB-33 and PTB-35 require a nested
  `dcc:relativeUncertainty/dcc:relativeUncertainty`. The deprecated scalar
  child is `dcc:relativeUncertaintySingle`. The current representation
  uses `dcc:relativeUncertaintyValue` under the uncertainty record.
- PTB-56 and PTB-57 select XSD type names. The corresponding elements are
  `dcc:dateTimeXMLList` and `dcc:conformityXMLList`.
- Every input must pass the pinned XSD validator. The local `VERSION` error
  is therefore exercised [separately](../tests/test_schematron.py) by removing
  the required attribute. PTB-19 produces a warning on every rc.4 input.

The unmodified source has no assertion IDs. A source change, including one
pulled by Nightly, requires reviewing the source lines, ID mapping, expectations
and SHA-256 fingerprint. The comparison normalizes line endings before hashing.

## Scope

- The XSD remains the first validation layer. A successful XSD check does not
  imply conformance with every recommendation. The local rules express project
  policy. They do not establish PTB certification.
- The reference cases use the pinned dcclib XSD validator. Some other validators
  may reject unresolved `xs:IDREFS` during XSD validation. The local reference
  rule checks all tokens against IDs on DCC elements.
- For DCC 3.4.0, shared measurement context can sit above a measurement result.
  Lists can nest. A declaration on a sibling must never apply to another branch.
- New relative uncertainties under `uncertainties/uncertainty` can stand alone.
  The legacy ratio advisory checks only `relativeUncertaintySingle` against
  expanded uncertainty on the same real, for decimal inputs and units
  `\one`, `\percent` and `\ppm`. It avoids division and does not infer a
  ratio for scientific notation, NaN, other units, vector or formula inputs.
  A discrepancy can reflect rounding. Uncertainty propagation and calibration
  models belong to the separate metrology suite.
- Alpha-2 codes are fixed data from Debian [iso-codes](https://salsa.debian.org/iso-codes-team/iso-codes)
  4.18.0-1, fields `alpha_2` of `iso_639-2.json` and `iso_3166-1.json`.
  No network access or system package is required at runtime.
- Token lists require one ASCII space. Upstream accepts individual tabs or
  newlines. This is a profile convention beyond XML Schema whitespace handling.
