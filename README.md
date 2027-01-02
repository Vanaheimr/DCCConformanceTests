# Digital Calibration Certificate Conformance Tests

[![CI](https://github.com/Vanaheimr/DCCConformanceTests/actions/workflows/ci.yml/badge.svg)](https://github.com/Vanaheimr/DCCConformanceTests/actions/workflows/ci.yml)
[![Nightly](https://github.com/Vanaheimr/DCCConformanceTests/actions/workflows/nightly.yml/badge.svg)](https://github.com/Vanaheimr/DCCConformanceTests/actions/workflows/nightly.yml)

This suite checks whether independent implementations can exchange Digital
Calibration Certificates without losing data. It targets the PTB
[**DCC 3.4.0-rc.4** schema](https://gitlab1.ptb.de/d-ptb/dcc/xsd-dcc/-/tree/v3.4.0-rc.4)
with **D-SI 2.3.0**.

[DCC.NET](https://github.com/Vanaheimr/DCC.NET) and
[DCC.TS](https://github.com/Vanaheimr/DCC.TS) exchange XML, mCBOR-DCC and
signed certificates. Both run Schematron and metrology checks.
[DCC.RS](https://github.com/Vanaheimr/DCC.RS) validates XSD offline and exchanges
complete certificates in canonical XML and mCBOR-DCC v1, plus D-SI quantities.
It signs and verifies XMLDSig and COSE with both peers. The three libraries
check [offline X.509 paths](docs/signatures.md#offline-x509-certificate-paths),
[exchange encrypted private keys](docs/signatures.md#private-key-exchange)
and verify XMLDSig and COSE signatures made with the imported keys. All three run
Schematron, first-order GUM, scalar and joint Monte Carlo propagation,
[uncertainty budgets, GUM validation, calibration, MPE and JCGM 106 risk assessment](docs/metrology.md)
and [scalar and joint DCC statement checks](docs/metrology.md#conformity-statements-in-complete-certificates).
All three also check [verification verdicts and resource limits](docs/verification.md).
Rust and TypeScript repeat these checks and exchange statements in the browser.
[Generated certificates and mutations](docs/generation.md) exercise all three
implementations and both browser APIs, including freshly signed XML and COSE.
The [WebAssembly tests](docs/browsers.md#rust-webassembly) and
[DCCValidator](https://github.com/Vanaheimr/DCCValidator) run Rust and
TypeScript side by side in Chromium, Firefox and WebKit. The validator
links findings to the document tree, compares both engines' results and
plots measurements, calibration curves, uncertainty intervals and matrices.
Its [laboratory](docs/browsers.md#uncertainty-and-conformity-laboratory)
compares GUM and Monte Carlo results and shows how guard bands affect decisions.
The suite compares results with original documents, PTB schema validation, frozen bytes
and independent calculations. It also checks that invalid inputs are rejected.

## Run locally

Install Git, Python 3.14, Node.js 26 with npm, the .NET 11 SDK and stable Rust
with Cargo and rustup. The [browser build](docs/browsers.md#rust-webassembly)
also uses curl and tar. Initialize the submodules and environment from the repository root.

```sh
git submodule update --init
python -m venv .venv
```

Activate with `.venv\Scripts\Activate.ps1` in PowerShell or
`source .venv/bin/activate` in Bash. Build once, then run a focused check
or the full default suite.

```sh
python build.py
python conformance.py --suite xml --strict
python conformance.py --strict --export
```

Each run replaces `results/report.json`. Check the recorded revisions,
failures, skipped groups and upstream differences.
[CI](.github/workflows/ci.yml) tests pinned revisions on Ubuntu and Windows.
[Nightly](.github/workflows/nightly.yml) expands the test matrix and follows
upstream implementations while keeping the PTB schema pinned.

## Documentation

- [Running tests, replaying failures and reading reports](docs/running.md)
- [Suite index](docs/README.md) and [implementation coverage](docs/implementations.md)
- [Native and browser benchmarks and performance history](docs/benchmarks.md)
- [Browser and npm package tests](docs/browsers.md)
- [Known findings](docs/FINDINGS.md) and [roadmap](docs/ROADMAP.md)
