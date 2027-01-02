# Browser interoperability

[Documentation](README.md) · [Project overview](../README.md)

The [encrypted key exchange](signatures.md#encrypted-browser-exchange) and
[browser crypto benchmarks](benchmarks.md#browser-signature-benchmarks)
run separately with `python -m tools.browser_crypto` after the build.

Both Ubuntu and Windows CI jobs run [Playwright](../runners/browser.mjs) in Chromium,
Firefox and WebKit. Each engine verifies all 18 RFC and 15 NIST reference vectors,
runs XSD validation and XML parse/serialize round-trips (cross-checked by
DCC.NET), converts all 13 scalar readings to SI base units, encodes and decodes
Metrological CBOR Tag 44252 against golden vectors, verifies byte-for-byte
`mCBOR-DCC (v1)` wire identity against DCC.NET, exchanges `COSE_Sign` (Tag `98`)
multi-signatures (classical, dual-hybrid, and atomic composite ML-DSA), bridges
DCC.NET XMLDSig-signed XML through browser `COSE_Sign` `mCBOR-DCC` back to
reconstructed XML verified by DCC.NET, reads signed XML documents from
.NET or the Node adapter and signs fresh XML. Each engine also reads Rust
XMLDSig and COSE output and passes fresh signatures to the native Rust verifier.
The browser rejects wrong keys and changed measurements. The selected
peers verify the browser output. Nightly exchanges all 18 RSA/ML-DSA dual
profiles with each browser in both XMLDSig and `COSE_Sign`.
Each browser signs and verifies all three
HashML-DSA variants in CI and Nightly. Each browser verifies all twelve HashSLH-DSA
XML profiles in Nightly. Browser key generation and signing sample the 128f
variants of pure SLH-DSA and HashSLH-DSA and include every other selected profile.
The engine versions, successful exchanges and any per-engine errors are
recorded in `results/browser.json`.

## Rust WebAssembly

[The Wasm runner](../runners/wasm.mjs) loads the Rust module and DCC.TS
inside each browser. It never calls the native Rust runner. Both readers
and writers must reproduce the source-checked XML and mCBOR-DCC bytes
for 308 CI or 370 Nightly documents. Both validators compare every finding
on the 608 Schematron inputs with SaxonC. Negative cases cover XML version,
dates, malformed decimals and truncated or trailing binary data.

Fresh P-256, Ed25519, ML-DSA-44 and composite ML-DSA-44/Ed25519 keys exercise
XMLDSig and COSE in both directions. The tests distinguish embedded keys
from independent pins and reject wrong keys, changed readings, signature
mutations and incorrect external AAD. Private keys stay in the browser.

The [verification adapter](../runners/wasm-verification.mjs) replays the
[verification and resource matrices](verification.md) in both implementations.
It also signs XML and COSE inside the browser with each library and checks
both readers against the same independent expectations. Each matrix adds
16 live cases per reader and engine. The report separates shared inputs
from live exchanges in `results/wasm.json`.

The [simulation adapter](../runners/wasm-simulation.mjs) supplies JavaScript
measurement functions to the Rust sampler and propagation APIs. Each engine
executes 33 scalar and 37 joint cases in CI, or 40 and 44 in Nightly.
The [Python checker](../suite/metrology/wasm_checks.py) compares results
against the decimal and projection oracles exported by the native suite.
It checks the order of every captured draw. WebAssembly reads .NET and live
browser TypeScript samples, recomputes their statistics and round-trips the
typed D-SI intervals and regions for TypeScript to inspect. TypeScript also
reads the samples, intervals and both region encodings emitted by WebAssembly.
The host validates those outputs against D-SI and sends them to DCC.NET.
Each browser therefore covers all four directions between WebAssembly
and its TypeScript and .NET peers.

```sh
python conformance.py --suite metrology --strict --export
node runners/browser.mjs --metrology
node runners/wasm.mjs --metrology
```

`python build.py` invokes the [Wasm build](../libs/DCC.RS/scripts/build-wasm.mjs).
It installs the rustup target and verifies the pinned wasm-bindgen archive on
x64 Windows and Linux. For other platforms, install wasm-bindgen-cli 0.2.132
or set `WASM_BINDGEN` to the absolute path of that executable.

```sh
python conformance.py --suite rust --strict --export
node runners/wasm.mjs --rust
python conformance.py --suite schematron --strict --export
node runners/wasm.mjs --schematron
python conformance.py --suite generated --strict --export
node runners/browser.mjs --generated
node runners/wasm.mjs --generated
```

After a full export, run `node runners/wasm.mjs` without a selector.
The [generated matrix](generation.md#browser-exchange) runs both browser
implementations against every base case, mutation, fixed regression and
native signature scenario. The WebAssembly runner also calls Python to
check freshly signed browser documents in .NET, Node and native Rust.
Keep the virtual environment active and the corresponding export in place.

The metrology run compares Rust/Wasm with the Python references and live
DCC.TS for first-order GUM, uncertainty budgets, calibration curves,
permissible errors, GUM validation and JCGM 106. The table checks run
73 GUM and 60 calibration cases in CI, or 113 and 144 in Nightly. Both
browser APIs exchange D-SI covariance matrices and calibration tables in
compact and structured form. Each curve transfer includes the live and
corrected mCBOR readings. WebAssembly exchanges these inputs and outputs
with browser TypeScript and native .NET in both directions.

The decision checks run 90 cases per engine in CI and 119 in Nightly.
WebAssembly issues 23 certificates in CI and 43 in Nightly. Both peers
read each one as XML and mCBOR-DCC and supply both formats back for
verification. This gives 184 or 344 transfers per engine. The checker
compares the bytes from all three writers, the unchanged draft and the
independently computed verdicts. It also checks mutated statements on the
original XML and repeats representable semantic mutations on binary input.
Each run writes
`results/wasm.json`. CI also tests
[DCCValidator](../libs/DCCValidator) with `DCC_RS_DIR=../DCC.RS` and
`DCC_TS_DIR=../DCC.TS` from its own directory. Run
`python -m tools.certificate_paths` in the suite root first and set
`DCC_PATH_CASES=../../results/certificate-paths.json` in the validator
to replay all [CA path cases](signatures.md#offline-x509-certificate-paths)
in both engines in Chromium, Firefox and WebKit. The UI tests also change
the configured root and verification time and inspect the signature details.
The [inspector tests](../libs/DCCValidator/tests/inspector.mjs) cover duplicate
and one-sided findings, offset reporting and namespace-aware indexing.
In all three browsers the [UI tests](../libs/DCCValidator/tests/browser.mjs)
follow a date error to the exact XML element, resolve attribute references
under alternate prefixes and compare different XSD diagnostics for the same
invalid number. Binary previews use the shared decoded XML without changing
the original bytes.

The same job sets `DCC_GOLDEN_DIR=../../vectors/golden`. Before launching browsers,
the [golden comparison](../libs/DCCValidator/tests/golden.mjs) checks the
projection of all 111 original XML inputs against the frozen mCBOR-DCC files
decoded by both engines. At least 103 inputs supply readings and 19 include
matrices. Each browser opens
the [calibration curve](../vectors/golden/calibration-curve/input.xml) and
[covariance](../vectors/golden/covariance/input.xml) in source XML and frozen
mCBOR-DCC. The checks require five paired readings, reference uncertainty
bars, the selected covariance 0.000001 and its normalized value 0.166667
from variances 0.000004 and 0.000009. The [validator example](../libs/DCCValidator/src/analysis.xml)
also exercises asymmetric intervals, zoom, matrix selection, invalid symmetry,
navigation and signed COSE input. [Unit tests](../libs/DCCValidator/tests/measurements.mjs)
cover exact decimal coordinates, structured and compact lists and missing
correlations. These projections leave the verification report unchanged.

### Uncertainty and conformity laboratory

The [validator laboratory](../libs/DCCValidator/README.md#uncertainty-and-conformity-laboratory)
runs DCC.TS and DCC.RS WebAssembly locally. Its [numerical tests](../libs/DCCValidator/tests/lab.mjs)
compare both engines with independent decimal references for a two-input
linear model. They cover independent and correlated normals, symmetric and
shortest intervals, cancellation with a singular covariance, invalid correlation
matrices and decisions at the inner, tolerance and outer boundaries.
The [Monte Carlo reference](../vectors/monte_carlo.py) supplies the seeded draws
and interval calculations. Variance and decision status must agree exactly.
The UI compares the other reported quantities at 12 significant digits.

Playwright checks the histogram counts, changed correlation, conditional pass,
invalid guard width, import of a D-SI point and its standard uncertainty,
and the absence of a decision without limits. It downloads the validation
report again to check that the scenario left it unchanged. The same tests run
in Chromium, Firefox and WebKit, including the German mobile layout.

## Exchange with native Rust

Each browser uses DCC.TS to read and rewrite result quantities from
[the Rust adapter](../runners/rust). The [browser checks](../runners/browser-rust.mjs)
compare its mCBOR-DCC bytes with the .NET reference after all three codecs
have passed the XML source comparisons. Rust reads the browser XML back and
the suite checks its effective points against the original input. The report
stores the number of successful documents per engine in `rustQuantities`.

Each engine also validates complete canonical DCCs from Rust with DCC.TS.
The browser decodes the Rust payloads and encodes the XML independently.
Native Rust reads both browser outputs. Each exchange must reproduce the
source-checked canonical XML and the exact binary payload, including any
opaque signature blocks. The report records these 308 CI or 370 Nightly
exchanges per engine in `rustDocuments`.

The [Schematron checks](schematron.md#native-validation-and-exchange)
compare browser and native diagnostics with SaxonC in both directions.
The metrology checks exchange scalar and joint decisions as canonical
XML and mCBOR-DCC with both Rust and .NET. Run the corresponding suite
with `--strict --export`, then use `node runners/browser.mjs --schematron`
or `node runners/browser.mjs --metrology`.

```sh
python conformance.py --suite rust --strict --export
node runners/browser.mjs --readings
```

## Browser package matrix

[Isolated consumers](../tools/browser_packages.py) complement the full source-based
exchange above. Each row runs in Chromium, Firefox and WebKit twice, once
importing only `@vanaheimr/dcc` and once adding `@vanaheimr/dcc/crypto`.

| Consumer | Source | When |
| --- | --- | --- |
| `checkout` | Built DCC.TS checkout and its installed dependencies | CI and Nightly |
| `packed` | Fresh `npm pack` tarball installed in an empty consumer, checked against the pack integrity | CI and Nightly |
| `release` | [Registry lockfile](../runners/npm-release/package-lock.json) with DCC 0.7.0, COSE 0.21.0, Metrological CBOR 0.16.0 and PTB dcc-js 2.0.0-rc.4 | CI and Nightly |
| `latest` | Fresh resolution of `@vanaheimr/dcc@latest` and its runtime dependencies | Nightly |

The package installations disable lifecycle scripts. The [runner](../runners/browser-packages.mts)
checks the esbuild input graph for dependencies outside each consumer and
checks that the optional entry appears only in the crypto bundle. Each page
loads an ES module in a fresh HTTPS context. External requests and Node
globals fail the checks. The core still provides signature APIs that take
keys supplied by callers.

[Browser checks](../runners/package-checks.mts) cover the 111 frozen documents,
D-SI decimal scale, prohibited DTDs, schema versions, 35 uncertainty cases
and the generated certificates below. Every package also runs the three
[signed-zero regressions](generation.md#generated-certificates-and-reduction)
in full CI and Nightly runs. The pinned release also round-trips
three readings through the published PTB package. Crypto pages verify all
five frozen COSE messages, check all 12 XMLDSig verdicts, reject mutations and reproduce Ed25519 XMLDSig
and COSE bytes. They create fresh XML and COSE signatures using WebCrypto
P-256, ML-DSA-65, their dual combination and the atomic composite profile.
DCC.NET verifies all eight outputs per crypto page. Generated private keys
stay in the browser.

All consumers, including the published packages, face the same requirements
without exceptions. Any mismatch fails the run. A later preservation fix in
DCC.TS can therefore require a new release before the `release` and `latest`
rows pass again. See `results/browser-packages.json` for
package versions and integrity, bundle sizes and hashes, per-group check
counts and failures. The 18 CI configurations and 24 Nightly
configurations are counted separately from `results/report.json`.

After building and installing the Playwright engines, run the focused matrix
from the repository root with

```sh
python conformance.py --suite golden --strict --export
python conformance.py --suite uncertainty --strict --export
python conformance.py --suite generated --strict --export
python -m tools.browser_packages
python -m tools.browser_packages --latest
```
