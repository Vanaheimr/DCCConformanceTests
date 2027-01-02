# AGENTS.md — `Vanaheimr/DCCConformanceTests`

Guidelines and invariants for AI coding agents working in this repository.

## 1. Project Overview

- **Purpose:** Cross-implementation conformance suite for the **PTB Digital Calibration Certificate DCC 3.4.0-rc.4** with **D-SI 2.3.0**. It compares independent implementations on the same inputs. It is not a library and publishes no package.
- **Implementations under test (`libs/`, Git submodules):**

  | Submodule | Role |
  | --- | --- |
  | [`DCC.NET`](https://github.com/Vanaheimr/DCC.NET), [`DCC.TS`](https://github.com/Vanaheimr/DCC.TS) | The two Vanaheimr implementations of DCC-XML, XMLDSig, `mCBOR-DCC (v1)` and `COSE_Sign` |
  | [`DCC.RS`](https://github.com/Vanaheimr/DCC.RS) | Native and WebAssembly XML, mCBOR-DCC, XSD, Schematron, XMLDSig, COSE, Monte Carlo, GUM validation and JCGM 106 risk assessment. First-order GUM, budgets, calibration and MPE also run in WebAssembly. Scalar and joint decisions, joint risk estimation and DCC statement checks run on both targets. Both also participate in the verification and resource limit matrices. Private key exchange with XMLDSig and COSE proofs runs natively and inside browser workers. |
  | [`DCCValidator`](https://github.com/Vanaheimr/DCCValidator) | Browser application comparing DCC.TS and DCC.RS WebAssembly locally |
  | [`COSE.NET`](https://github.com/Vanaheimr/COSE.NET), [`MetrologicalCBOR.NET`](https://github.com/Vanaheimr/MetrologicalCBOR.NET) | COSE interoperability peer and build dependency of DCC.NET |
  | `dcclib`, `dcc-js`, `xsd-dcc` | PTB reference validator, PTB TypeScript implementation and the PTB schema, all from `gitlab1.ptb.de` |

- **Documentation:** `README.md` gives the quick start. [The suite guide](docs/README.md) links to the detailed checks. `docs/MCBOR-DCC.md` specifies the shared binary profile, `docs/FINDINGS.md` records deviations, `docs/CRYPTO.md` compares the crypto APIs and `docs/ROADMAP.md` tracks completed and open work.
- **Repository Map:**

  | Path | Scope |
  | --- | --- |
  | `conformance.py`, `suite/cli.py` | Entry point. Selects suites, collects checks and writes `results/report.json`. |
  | `suite/`, `suite/schema/`, `suite/crypto/`, `suite/metrology/` | One module per topic. They create the inputs, call the adapters and compare the results. |
  | `suite/schema/xsd_paths.py` | Offline inventory of the DCC, D-SI and XMLDSig schema paths. |
  | `tools/crypto_benchmarks.py` | Native key and signature timings. Keep generated keys and PKCS#8 inside each process. Compare only public proofs across runners. |
  | `tools/browser_crypto.py` | Browser exchange of encrypted PKCS#8 with timed key and signature operations. Keep passwords and encrypted keys inside the worker. |
  | `tools/browser_benchmarks.py` | Browser latency and resident memory snapshots for DCC.RS Wasm and DCC.TS. |
  | `tools/benchmark_history.py` | Compare matching benchmark snapshots and report changes in latency and memory. |
  | `tools/benchmarks.py` | Isolated native conversions, timing samples and OS process memory counters on Windows and Linux. |
  | `tools/browser_packages.py` | Isolated browser consumers for the checkout, the packed tarball and the published npm packages. |
  | `build.py` | Installs the dependencies and builds all implementations and adapters. |
  | `tools/ptb_diagnostics.py` | GitHub Actions checkout diagnostics. |
  | `runners/rust/` | Native adapter for DCC.RS. |
  | `runners/wasm.mjs` | Direct DCC.RS WebAssembly and DCC.TS checks, including `--generated`, `--verification` and `--resources`, in Chromium, Firefox and WebKit. |
  | `runners/net/` | .NET adapter for DCC.NET, DCC.Portable and COSE.NET. |
  | `runners/*.mjs`, `runners/*.mts` | Node and browser adapters for DCC.TS, `@vanaheimr/cose` and dcc-js. |
  | `vectors/` | Shared inputs, expected values and the frozen corpus in `vectors/golden/`. |
  | `schematron/` | Local Schematron profile and the inventory of the PTB rules. |
  | `tests/` | Unit tests for the vectors, reference calculations and comparison rules. |
  | `results/` | Generated output, ignored by Git. |

## 2. Non-Negotiable Test Invariants

1. **Independent expectations:**
   - Derive expected values from the source document, a specification, an independent calculation or the PTB reference. Never copy them from the implementation under test.
   - Independent implementations can lose the same field. Compare every reconstructed document with its source, including Rust and browser outputs.
2. **Never weaken a check to make a run pass:**
   - Do not delete cases, relax comparisons or mark a failure as known without a reproduced cause. Describe accepted deviations in `docs/FINDINGS.md`, limited to the exact case and error.
   - Edit libraries directly in their Git repositories under `libs/`. This includes changes to external implementations for testing. Commit library fixes in the corresponding repository, then update the submodule pin here.
   - Skipped groups must stay visible in the report.
3. **Frozen fixtures:**
   - CI reads `vectors/golden/` without updating it. Follow the maintenance rules in [its README](vectors/golden/README.md). Review intentional changes byte by byte, cross-check them with a second implementation and state the reason in the commit.
   - Do not remove paths from `vectors/xsd-coverage.txt`. Losing coverage of a listed path fails the run.
4. **One schema version:** The suite targets 3.4.0-rc.4 only. A migration changes the schema pin, version guards, fixtures and all three library bundles together. The `xsd-dcc` pin stays fixed in Nightly too.
5. **Exact values:** Preserve decimal strings, trailing zeros and scale. Do not pass measurement values through binary floating point. Verify signatures on the original bytes, never on reformatted or re-encoded documents.
6. **Trust and keys:**
   - An embedded key or certificate proves integrity only. Tests must check `authenticated` separately from `valid`.
   - Generate keys per run and keep private keys inside the runner or browser that created them, except in the dedicated private key exchange. The public Ed25519 test seed in the golden corpus is the only fixed signing key there.
7. **Meaningful negative cases:** Every negative case needs a valid counterpart and should fail for the intended reason only. For example, an altered certificate that keeps its public key tests the signed thumbprint. One with another key is rejected anyway.

## 3. Build and Verification

Requirements are Python 3.14, Node.js 26 with npm, the .NET 11 SDK, stable Rust with Cargo and rustup, curl and tar. Run commands from the repository root with the virtual environment active. See [Run locally](README.md#run-locally) for the first checkout and [browser checks](docs/browsers.md) for focused runs.

```bash
python build.py
python -m unittest discover -s tests
python conformance.py --strict --export
node runners/node_modules/playwright/cli.js install chromium firefox webkit
node runners/browser.mjs
node runners/wasm.mjs
python -m tools.browser_packages
python -m tools.certificate_paths
cd libs/DCCValidator
npm ci --ignore-scripts --no-audit
DCC_RS_DIR=../DCC.RS DCC_TS_DIR=../DCC.TS DCC_PATH_CASES=../../results/certificate-paths.json npm test
cd ../..
```

- Repeat `python build.py` after moving a submodule. The adapters otherwise test the previous build. It also type-checks the Node and browser adapters.
- The browser, WebAssembly and package runners read the files that `conformance.py --export` wrote. Run the export first, with the same scope. The validator uses the suite's Rust and TypeScript checkouts. Set `DCC_PATH_CASES` to replay the fresh public XMLDSig and COSE path cases from `tools.certificate_paths` in all three browsers.
- Run `python -m tools.benchmarks`, `python -m tools.crypto_benchmarks`, `python -m tools.browser_benchmarks` and `python -m tools.browser_crypto` sequentially on Windows or Linux. Use `--extended` for large inputs and all 94 signature profiles. Avoid concurrent tests while collecting timing data. Require exact reference bytes and complete measurements. Run `python -m tools.benchmark_history` after measurement. Keep performance warnings informational in CI and Nightly.
- Each run of `conformance.py` replaces `results/report.json`. Do not run two of them in the same checkout at the same time.
- Use `--suite NAME` for one topic, `--case ID` or `--profile NAME` to replay a single failure and `--seed` for generated certificates. `python conformance.py --help` lists the suites.
- `--suite generated --strict --export` exercises all three native readers and writers. Follow it with `node runners/browser.mjs --generated` and `node runners/wasm.mjs --generated`. The latter also sends fresh public signature fixtures back to the native readers. Keep the export unchanged until both runners finish.
- `--suite private-keys` isolates the encrypted PKCS#8 exchanges that also run under `signatures`. Each importer signs both XML and mCBOR-DCC with the same key. Require authenticated XMLDSig and COSE verification by the exporter. Use `--extended --require-pq` for all 94 profiles. Keep passwords, comparison keys, tags and PEM out of diagnostics and artifacts.
- `--strict` also fails on known deviations. `--require-pq` fails if .NET ML-DSA is unavailable. CI uses it on Linux and Nightly uses it on both platforms.
- Run `--extended` for changes to signature profiles, mutations or vectors. Nightly covers this scope and also updates every submodule except `xsd-dcc` to its remote default branch.
- `--raw-ptb --strict` disables the PTB adaptations and is expected to fail. It is a diagnostic, not part of the gate.

When adding a check:

- Cover both directions for every participating implementation, including native Rust. Exercise WebAssembly directly in all three engines for browser APIs.
- Give each check a unique, stable name containing writer, reader and case. Reports and coverage counts depend on these names.
- Keep the adapters thin. Expected results and comparisons belong in Python.
- For simulation changes, run `python conformance.py --suite metrology --extended --strict --export`, then both `node runners/browser.mjs --metrology` and `node runners/wasm.mjs --metrology`. Preserve the independent scalar and projection oracles. Keep vector coordinates together for each draw.
- Update the affected guide under `docs/`. Keep the overview in `README.md` current and update `docs/ROADMAP.md` when an item is completed.

## 4. Submodule Updates

- Pin only commits that are pushed to the library's `master` branch. CI cannot fetch local commits.
- Move DCC.NET and DCC.TS together when a change affects their shared format, then run the full gate.
- Commit new pins together with the tests that need them.

## 5. Git & Multi-Remote Push Policy

- Sign off commits (`git commit -s -m "..."`; GPG commit signing is enabled in local git config).
- **Always push to all three configured remotes** whenever pushing commits:
  1. `origin` — `git@github.com:Vanaheimr/DCCConformanceTests.git`
  2. `git1` — `ssh://git@git1.graphdefined.com:5001/Vanaheimr/DCCConformanceTests.git`
  3. `git2` — `ssh://git@git2.graphdefined.com:5002/Vanaheimr/DCCConformanceTests.git`
- Do not commit anything from `results/`.

## 6. Language & Style Conventions

- Keep all source code, comments, check names, commit messages and documentation in **English**.
- Communicate with the maintainer in **German** unless requested otherwise.
