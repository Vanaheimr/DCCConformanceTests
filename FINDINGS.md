# DCC 3.4.0-rc.4 interoperability findings

These active differences were reproduced locally with PTB schema `d14a3dc`,
DCC.NET `0e8743a`, DCC.TS `d3db3d4` (`v0.2.0`), dcc-js `3794475` and dcclib
`14cb81a`. Run the commands after [building](README.md#run-locally).
Each command exports its XML input and returns a failing status while the
difference persists. Multiple writer and reader paths can expose one finding.

## JS-01 — unbound namespace prefix after rewriting

```sh
python conformance.py --case prefix-aliases --strict --export
python conformance.py --case prefix-default --strict --export
```

The input binds DCC to a different prefix or the default namespace.
DCC.TS and DCC.NET read and exchange both inputs. dcc-js writes a root
element with an undeclared `dcc` prefix. The XML parser reports namespace
error 201. This invalid output cannot enter the second reader stage.

## XML-01 — invalid Base64 accepted by the reference validator

```sh
python conformance.py --case mut-base64-2 --strict --export
```

The attachment's `dataBase64` is `%%%!`, outside the Base64 alphabet.
DCC.TS and both DCC.NET validation paths reject it. The pinned dcclib
validator using lxml 6.2.1 accepts this case. This observation concerns the
combined validation stack. The expected verdict remains invalid.

## Resolved findings

- **NET-01 — duplicate XML IDs** (resolved in DCC.NET `0e8743a`):
  `DCCSchema.CreateValidatingReaderSettings` in
  [DCCSchema.cs](libs/DCC.NET/DCC/Schemas/DCCSchema.cs) now sets
  `XmlSchemaValidationFlags.ProcessIdentityConstraints` alongside
  `ReportValidationWarnings`, so `Validate(Stream)` and `ValidateAsync(Stream)`
  reject duplicate `xs:ID` values (`mut-duplicate-20-item`) identically to
  `Validate(XDocument)`, DCC.TS and dcclib.
- **NET-02 — repeated city lost on serialization** (resolved in DCC.NET `0e8743a`):
  `DCCLocation` in
  [DCCContactsAndHash.cs](libs/DCC.NET/DCC/Model/Common/DCCContactsAndHash.cs)
  now preserves all repeated `xs:choice` elements and their order via
  `DCCLocation.Fields`, so `mut-duplicate-32-city` and `mut-duplicate-42-city`
  round-trip losslessly across DCC.NET, DCC.TS and dcc-js.
