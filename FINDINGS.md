# DCC 3.4.0-rc.4 interoperability findings

These differences were reproduced locally with PTB schema `d14a3dc`,
DCC.NET `894b091`, DCC.TS `d27c912`, dcc-js `3794475` and dcclib
`14cb81a`. Run the commands after [building](README.md#run-locally).
Each command exports its XML input and returns a failing status while the
difference persists. Multiple writer and reader paths can expose one finding.

## NET-01 — duplicate XML IDs

```sh
python conformance.py --case mut-duplicate-20-item --strict --export
```

Duplicating the meter produces two items with `id="meter"`. The stream
overload of `DCCSchema.Validate` accepts this document. The XDocument overload,
DCC.TS and dcclib reject it. The stream settings in
[DCCSchema.cs](libs/DCC.NET/DCC/Schemas/DCCSchema.cs) set
`ReportValidationWarnings` without `ProcessIdentityConstraints`.
The known verdict requires the two .NET overloads to disagree in this direction.

## NET-02 — repeated city lost on serialization

```sh
python conformance.py --case mut-duplicate-32-city --strict --export
python conformance.py --case mut-duplicate-42-city --strict --export
```

The PTB `locationType` permits repeated choices. Adding Berlin after the
laboratory city Jena or customer city Köln leaves the certificate valid.
DCC.NET serializes only the first city. DCC.TS and dcc-js retain both.
The comparison recognizes this finding only when removing the second city
from the input accounts for the complete difference on a path involving .NET.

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
