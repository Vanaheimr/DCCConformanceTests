# DCC 3.4.0-rc.4 interoperability findings

[Documentation](README.md) · [Project overview](../README.md)

Two upstream issues affect three checks with PTB schema `d14a3dc`,
DCC.NET `5197976`, DCC.TS `06ec5af`, dcc-js `3794475` and dcclib
`14cb81a`. The suite runs the original inputs first. It records the
unmodified failures in `results/report.json` under `upstreamDeviations`
and checks the adapted paths separately. A future upstream fix removes
the corresponding entry automatically. Neither PTB checkout is modified.

After [building](running.md#run-locally), compare the adapted and raw runs.
The second command currently fails with three known deviations.

```sh
python conformance.py --suite xml --extended --strict
python conformance.py --suite xml --extended --strict --raw-ptb
```

## JS-01 — unbound namespace prefix after rewriting

```sh
python conformance.py --case prefix-aliases --raw-ptb --strict --export
python conformance.py --case prefix-default --raw-ptb --strict --export
```

The inputs bind DCC and D-SI to `cert` and `unit`, or DCC to the default
namespace. [XML namespace identity](https://www.w3.org/TR/xml-names/#ns-qualnames)
is independent of prefix spelling. [DCCDocument.fromXml](https://gitlab1.ptb.de/d-ptb/dcc/development/dcc-js/-/blob/37944754af2de93f8e802bd140fdcaebf362b0f0/src/DCCDocument.ts)
strips only literal `dcc:` and `si:`. With aliases it loses certificate data.
In both cases the writer emits an undeclared `dcc` prefix (parser error 201).

Only this specific error on these two unsigned inputs triggers a retry.
`dcc-js+namespaces` binds the expected prefixes on a copy before parsing.
The suite compares the expanded names and values with the original, checks
the output against the schema and sends it to DCC.NET and DCC.TS. Other
errors and failures on the retry fail the run.

## XML-01 — invalid Base64 accepted by the reference validator

```sh
python conformance.py --case mut-base64-2 --raw-ptb --strict --export
```

The attachment's `dataBase64` is `%%%!`, outside the Base64 alphabet.
DCC.TS and both DCC.NET validation paths reject it. The pinned dcclib
validator using lxml 6.2.1 accepts this case. The same issue reproduces
with a single `xs:base64Binary` element in lxml alone.

After XSD success the suite checks each DCC `dataBase64` against the
[Base64 lexical rules](https://www.w3.org/TR/xmlschema-2/#base64Binary).
It removes only XML whitespace, decodes strictly and re-encodes to check
padding and unused bits. The `dcclib+base64` verdict is invalid. If dcclib
accepts a different explicitly invalid vector, the raw disagreement still
fails the run.

## Resolved findings

- **NET-03 — correlation spelling and time zone boundaries**. The DCC.NET
  document and stream validators at `1998446` accepted `nan` in a D-SI
  correlation list and a dateTime offset of `+14:01`. The reference XSD
  and DCC.TS rejected both. [DCCSchema](https://github.com/Vanaheimr/DCC.NET/blob/fbc2aecc809f9bcc824819d5f2ed35c2dee4ac40/DCC/Schemas/DCCSchema.cs)
  now restricts the numeric arm of the correlation union and the time zone
  syntax of date, dateTime and dateTime list items during offline compilation.
  The embedded schema files stay unchanged. Replay the
  [constraint suite](schema.md#xsd-facets-and-combinations) or run the
  [document and stream tests](https://github.com/Vanaheimr/DCC.NET/blob/fbc2aecc809f9bcc824819d5f2ed35c2dee4ac40/DCCTests/DCCSchemaTests.cs).
- **NET-01 — duplicate XML IDs** (resolved in DCC.NET `0e8743a`):
  `DCCSchema.CreateValidatingReaderSettings` in
  [DCCSchema.cs](https://github.com/Vanaheimr/DCC.NET/blob/fbc2aecc809f9bcc824819d5f2ed35c2dee4ac40/DCC/Schemas/DCCSchema.cs) now sets
  `XmlSchemaValidationFlags.ProcessIdentityConstraints` alongside
  `ReportValidationWarnings`, so `Validate(Stream)` and `ValidateAsync(Stream)`
  reject duplicate `xs:ID` values (`mut-duplicate-20-item`) identically to
  `Validate(XDocument)`, DCC.TS and dcclib.
- **NET-02 — repeated city lost on serialization** (resolved in DCC.NET `0e8743a`):
  `DCCLocation` in
  [DCCContactsAndHash.cs](https://github.com/Vanaheimr/DCC.NET/blob/fbc2aecc809f9bcc824819d5f2ed35c2dee4ac40/DCC/Model/Common/DCCContactsAndHash.cs)
  now preserves all repeated `xs:choice` elements and their order via
  `DCCLocation.Fields`, so `mut-duplicate-32-city` and `mut-duplicate-42-city`
  round-trip losslessly across DCC.NET, DCC.TS and dcc-js.

## Binary representations

Two additional probes use the [frozen voltage document](../vectors/golden/manifest.json)
with one reading changed. DCC.NET `a573ce6` and DCC.TS `5cb7581` produce
different deterministic payloads. These are separate interoperability cases
in the [wire vectors](../vectors/mcbor-dcc-v1.json).

- For `800.00` and `\metre\tothe{2}`, DCC.NET writes the product
  `[[15, 2]]` and DCC.TS writes the dedicated unit identifier `140`.
  Both decode to the same XML. DCC.RS emits the dedicated unit from XML
  and preserves either representation when re-encoding a binary document.
- For `1.20E+3` and `\volt`, DCC.NET emits the integer `1200` in a
  tag 44252 reading. DCC.TS and DCC.RS retain coefficient `120` and
  exponent `1` as a tag 4 decimal within a real map. Both values are
  numerically equal, but the integer loses the scientific scale.
  The positive-exponent wire check covers the scale-preserving writers.

The peers still need to agree on a single choice for these inputs before
they can join the common three-writer corpus.
