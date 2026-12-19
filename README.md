# Digital Calibration Certificate conformance tests

[![CI](https://github.com/Vanaheimr/DCCConformanceTests/actions/workflows/ci.yml/badge.svg)](https://github.com/Vanaheimr/DCCConformanceTests/actions/workflows/ci.yml)
[![Nightly](https://github.com/Vanaheimr/DCCConformanceTests/actions/workflows/nightly.yml/badge.svg)](https://github.com/Vanaheimr/DCCConformanceTests/actions/workflows/nightly.yml)

This suite targets **DCC 3.4.0 only**. The exact baseline is the PTB
[3.4.0-rc.4 tag](https://gitlab1.ptb.de/d-ptb/dcc/xsd-dcc/-/tree/v3.4.0-rc.4)
with D-SI 2.3.0. Results apply to that release candidate. Moving to a final
release requires updating the schema pin, version guard and fixtures together.

## What runs

| Implementation | Role |
| --- | --- |
| [DCC.NET](https://github.com/Vanaheimr/DCC.NET) | Validate XML, parse and serialize the certificate model |
| [DCC.TS](https://github.com/Vanaheimr/DCC.TS) | Validate XML, parse and serialize the certificate model |
| [PTB dcclib](https://gitlab1.ptb.de/d-ptb/dcc/dcclib) | Validate inputs and every serialized document against the PTB XSD using lxml |
| [PTB dcc-js](https://gitlab1.ptb.de/d-ptb/dcc/development/dcc-js) | Read and write valid certificates in both directions with the two Vanaheimr libraries |

[MetrologicalCBOR.NET](https://github.com/Vanaheimr/MetrologicalCBOR.NET) is a build dependency of DCC.NET.
The suite compares both bundled DCC schemas with the independent PTB checkout and
checks that the bundled D-SI and XMLDSig schemas agree across libraries. Validation
uses local imports. No certificate is sent to a service.

The [vectors](conformance.py) start from both libraries' minimal certificates.
They exercise Unicode and XML escaping, signed decimal readings, trailing zeros,
units and expanded measurement uncertainty. Negative cases cover missing and
duplicate elements, wrong order, impossible dates, decimal commas and invalid
coverage probabilities. Each validator must match the expected verdict.

Every writer's positive output passes through both other readers and their
serializers. The comparison preserves element order, namespace URIs, attributes
and leaf text. It ignores indentation, namespace prefixes, comments and
`xsi:schemaLocation`. This checks the selected XML cases only. Signature
verification, Schematron rules and metrological correctness are outside this suite.

## Run locally

Use Git, Python 3.14, Node.js 26 with npm and the .NET 11 SDK.
From the repository root, initialize the pinned sources and create a virtual environment.

```sh
git submodule sync
git submodule update --init
python -m venv .venv
```

Activate with `.venv\Scripts\Activate.ps1` in PowerShell or
`source .venv/bin/activate` in Bash on Linux. Then run

```sh
python build.py
python conformance.py
python conformance.py --extended
```

The build installs Python dependencies, runs `npm ci` in each Node project
and builds the .NET adapter. Repeat it after changing submodule revisions.
Once built, both test profiles run offline. A failed check returns a nonzero
exit code. Each completed run replaces `results/report.json` with the
submodule revisions, individual verdicts and failure details.

## GitHub Actions

- [CI](.github/workflows/ci.yml) runs the pinned suite on Ubuntu and Windows
  for pushes and pull requests to `master`.
- [Nightly](.github/workflows/nightly.yml) runs at 03:37 UTC on both platforms.
  It updates the five implementation and dependency checkouts to their remote
  default branches for that run, keeps the PTB XSD pinned and adds 32 decimal
  scale cases. A schema change upstream will surface as a mismatch.

Both workflows support manual dispatch and retain JSON reports for 14 days.

## Other readers considered

[Awazira.PDF](https://awazira.com/products/pdf/docs/industrial/conformity)
documents a DCC 3.4.0 reader. Its handling of the exact release candidate
needs verification before adding it. The published examples for
[Siemens PyDCC](https://github.com/siemens/pydcc) and
[MZW-DCC](https://github.com/Zwernemann/MZW-DCC) do not establish support
for this baseline. None of these candidates contributes to the verdicts.
