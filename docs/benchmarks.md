# Performance and memory benchmarks

[Suite guide](README.md) · [Running the suite](running.md) · [Binary profile](MCBOR-DCC.md)

- [Native conversions](#native-conversions)
- [Signature benchmarks](#signature-benchmarks)
- [Browser conversions](#browser-conversions)
- [Browser signature benchmarks](#browser-signature-benchmarks)
- [Performance history](#performance-history)

## Native conversions

After `python build.py`, run the [benchmark controller](../tools/benchmarks.py)
on Windows or Linux with the Python environment active. Keep other workloads idle.

```sh
python -m tools.benchmarks
python -m tools.benchmarks --extended
python -m tools.benchmarks --case series-3000 --operation xml-mcbor --warmup 20 --samples 100
```

Each invocation compares the release builds of [DCC.RS](../runners/rust/src/benchmark.rs)
and [DCC.NET](../runners/net/Benchmark.cs) with [DCC.TS on Node.js](../runners/benchmark.mjs).
The [browser comparison](#browser-conversions) runs separately.

## Workloads

| Input | CI | Nightly | Reference |
| --- | --- | --- | --- |
| `voltage` | yes | yes | [Single voltage reading](../vectors/golden/voltage) |
| `calibration-curve` | yes | yes | [Four-ring charger certificate](../vectors/golden/calibration-curve) |
| `covariance` | | yes | [Three-phase impedance](../vectors/golden/covariance) |
| `series-3000` | | yes | [XML list](../vectors/golden/xml-list) expanded to 3,000 voltages from `0.00` to `29.99` at scale two |
| `attachment-256k` | | yes | [Binary attachment](../vectors/golden/attachment) expanded to 256 KiB by repeating all 256 octets 1,024 times |

The controller prepares the larger cases by replacing one unique field independently
in each frozen input, canonical XML and mCBOR reference. It checks both XML
representations against the pinned XSD. No test writes to the golden corpus.

Every input takes four routes. `xml-xml` and `xml-mcbor` start with the source
XML string and include offline XSD validation. `mcbor-xml` and `mcbor-mcbor` start
with the same deterministic mCBOR bytes for all three readers. The destination
is either canonical UTF-8 XML or deterministic mCBOR-DCC. Each call parses
a new document and serializes the result. Each runner compares every output
with the first, including warm-ups. Python compares that first output byte for
byte with the independent target. Any mismatch fails the run.

## Reading the results

CI uses 5 warm-ups and 20 timed calls per process across 24 combinations.
Nightly uses 15 warm-ups and 60 timed calls across 60 combinations.
Each library, case and conversion runs in a fresh process, one at a time.
GitHub Actions displays the table in the job summary and stores both files
in the platform artifact. Local runs replace these files and leave
`results/report.json` untouched.

- `results/benchmarks.md` compares median and nearest-rank p95 latency in ms
  and peak resident memory in MiB side by side.
- `results/benchmarks.json` includes individual samples in ns, documents
  per second (sample count divided by total timed seconds), byte lengths,
  input and output SHA-256 digests, process memory, host and toolchain details
  and Git revisions.

The runners use monotonic clocks. Startup, transport, fixture preparation,
output comparisons and result encoding are outside the timed interval.
Runtime compilation and garbage collection can still affect measured calls.
The comparison covers public API behavior. For example, the Rust mCBOR
reader also rebuilds and validates XML and checks canonical re-encoding
internally. The numbers include that work.

The controller reads the resident set and its high-water mark twice, once
after input preparation and once after all calls, before response encoding.
Linux uses `VmRSS` and `VmHWM` from `/proc`. Windows uses `WorkingSetSize`
and `PeakWorkingSetSize`. The peak covers the whole process including
startup, input buffers, retained reference output, runtime and warm-up.
`peakGrowthBytes` is the increase in the high-water mark between the two
observations. It can be zero. Neither value measures allocations per call.

Compare like workloads on the same host and inspect repeated runs before
attributing changes to a library. Missing samples, inconsistent memory
counters, failed processes and incorrect outputs fail the job. There are
no speed or memory ranking thresholds.

## Rust validation and serialization

DCC.RS prepares the XSD validator once per thread. Validation of each input
starts a fresh run, including fresh ID tables and diagnostics. Reconstructing
an mCBOR certificate requires a full schema check of its XML representation,
an exact canonical XML comparison and a deterministic CBOR comparison.
The immutable model can then emit the same XML without repeating that
schema check. Changed XML, edited drafts and stricter limits still get
their applicable checks.

For before/after comparisons use the same release build settings, fixture
digests, host, warm-up and sample counts. Compare per-case medians.
A median of speed ratios gives each workload equal weight. Do not mix
timings from different operating systems or build configurations.

## Signature benchmarks

Run the [crypto controller](../tools/crypto_benchmarks.py) separately after
the build. The output files are independent of the conversion benchmarks
and `results/report.json`.

```sh
python -m tools.crypto_benchmarks
python -m tools.crypto_benchmarks --extended
python -m tools.crypto_benchmarks --profile ml-dsa-65+p256 --warmup 2 --samples 10
```

CI measures 21 profiles. Nightly measures [all 94](signatures.md#private-key-exchange),
including the 18 atomic composites and 35 ordered dual combinations. Each
profile gets a fresh process in [Rust](../runners/rust/src/crypto_benchmark.rs),
[.NET](../runners/net/CryptoBenchmark.cs) and [Node.js](../runners/crypto-benchmark.mjs).
The .NET runner uses the platform implementation for composite and SLH-DSA
keys where available, and DCC.Portable otherwise. EdDSA uses the portable
key API. The report records the selected runner. The separate key exchange
tests cover additional providers.

Each process loads the same [voltage certificate](../vectors/golden/voltage)
and runs one warm-up and three measured cycles by default. Each cycle
creates fresh keys. The timed operations for dual profiles include both
components in profile order.

| Stage | Work included |
| --- | --- |
| `generate` | Create the key or pair and extract public SPKI. |
| `export` | Export local, unencrypted PKCS#8 DER. No password derivation or transport. |
| `import` | Import that DER and extract SPKI again. Compare to the original outside the timer. |
| `xmlSign` | Serialize and sign the certificate with the imported key or keys. |
| `xmlVerify` | Verify XMLDSig using independent pins from the original keys and the profile policy. |
| `coseSign` | Encode mCBOR-DCC and create an attached COSE_Sign with the imported keys. |
| `coseVerify` | Verify COSE_Sign using the same pins and policy. |

These measurements include each public API's own serialization, validation
and provider overhead. Public verifier setup is outside the timers. The
process memory counters cover all seven stages together. A three-sample
p95 is the largest sample. Use longer runs for latency distributions.

Every cycle must authenticate both signatures. The controller checks the
last public sample against the XSD, unsigned source, frozen mCBOR bytes,
protected algorithms and embedded SPKIs. The two other libraries must
authenticate it in both formats with the original pins. This gives 252
directed checks in CI and 1,128 in Nightly. Failures invalidate the run.
Private keys and DER stay in their creating process. Reports exclude public
proofs, SPKIs and raw runner errors as well.

`results/crypto-benchmarks.json` contains raw nanosecond samples, median,
p95, operations per second, memory counters and environment information.
`results/crypto-benchmarks.md` lists median milliseconds by profile and
runner. The GitHub summary gives the median of profile medians for each
stage and the highest observed process peak for each implementation.

## Browser conversions

Build the suite and [install Playwright browsers](browsers.md). The
[controller](../tools/browser_benchmarks.py) reads the [same independent
fixtures](#workloads) as the native benchmarks without a conformance export.

```sh
python -m tools.browser_benchmarks
python -m tools.browser_benchmarks --extended
python -m tools.browser_benchmarks --engine firefox --case voltage --operation xml-mcbor --warmup 5 --samples 20
```

CI runs 48 combinations and Nightly runs 120 on each OS. Every combination
gets a fresh headless Chromium, Firefox or WebKit process tree. The
[adapter](../runners/browser-benchmark.mjs) loads only the implementation
under test from the checkout, using the release Wasm module or the bundled
TypeScript library. All requests stay inside Playwright. Setup, module
loading and transport are outside the timer.

The first three routes match the native conversion endpoints. For
`mcbor-xml-mcbor` **both** libraries decode to canonical XML, then parse
and encode it back to mCBOR. This exercises the public Wasm interface.
Compare that route only with the corresponding browser route. Each warm-up
and measured output must match the first byte for byte. Python compares
that output with the independently prepared target.

The browser uses `performance.now()` around batches of 16 conversions for
`voltage` and two for larger documents to reduce clock quantization.
CI uses three warm-up and ten measured batches. Nightly uses five and
twenty. `results/browser-benchmarks.json` preserves batch durations and
per-document averages in nanoseconds. Median and p95 describe those
averages. A zero-duration sample fails the run. The Markdown table in
`results/browser-benchmarks.md` and the job summary compares the two
libraries side by side. A TS / Rust ratio above one means a lower Rust median.

Python sums the resident sets of the browser processes below the Node
controller after loading and after measurement. Shared pages can count
more than once. These snapshots include browser overhead and exclude the
Node controller. They cannot establish a peak or allocations per call.
The JSON also records process counts and Rust's Wasm linear memory capacity
at both boundaries. This capacity includes unused space.

## Browser signature benchmarks

The [controller](../tools/browser_crypto.py) times the [encrypted exchange](signatures.md#encrypted-browser-exchange)
after `python build.py` and installation of the Playwright engines.
Run it separately from conversion and native benchmarks.

```sh
python -m tools.browser_crypto
python -m tools.browser_crypto --extended
python -m tools.browser_crypto --engine firefox --profile p256+ml-dsa-65 --warmup 1 --samples 5
python -m tools.benchmark_history --kind browser-crypto
```

Every cycle generates fresh keys on both sides. A row is attributed to the
library executing the timed operation. In a DCC.RS row, for example,
Rust generates and exports its own keys and verifies the proofs produced
by TypeScript. The same row measures Rust importing TypeScript keys and
using those keys to sign both formats.

| Stage | Browser API work |
| --- | --- |
| `generate` | Generate all component keys and extract public SPKI. |
| `export` | Encrypt local keys into PBES2 PKCS#8 PEM. |
| `import` | Decrypt the other implementation's PEM, import the keys and derive public SPKI. |
| `xmlSign` | Create XMLDSig including both co-signatures on dual profiles. |
| `coseSign` | Sign the attached mCBOR payload with one or both keys. |
| `xmlVerify` | Authenticate the original XML under the required family policy. |
| `coseVerify` | Authenticate the original COSE envelope under the same policy. |

The browser clock surrounds public API calls, including any asynchronous
provider work. The TypeScript certificate and Rust canonical XML and payload
are prepared beforehand. TypeScript verifies with prepared key handles.
Rust imports pins as part of its assessment API. Public proof transport,
negative controls and native cross-checks are outside the timed interval.
Export and import include password derivation, unlike the native DER timings.
The worker uses disposable keys with 1,000 PBKDF2 iterations for these tests.

Short stages repeat until the elapsed interval reaches 2 ms or 128 calls.
Each sample is the mean duration per operation in that batch. The last
output continues to the next stage. Zero durations fail. A single measured
cycle with no warm-up is the local default. With one sample, median and
p95 are both that sample. CI runs one warm-up and three measured cycles
for 21 profiles. Nightly runs three measured cycles for all 94 profiles,
omitting warm-up to limit the cost of the slower parameter sets. The
three-sample p95 is the maximum. Use `--warmup` and `--samples` for longer
comparisons. Different cycle counts have separate historical baselines.

`results/browser-crypto.json` stores the call counts, batch durations,
per-operation samples, median, p95, throughput and check counts.
`results/browser-crypto.md` lists medians per profile. No memory number is
attributed to individual libraries in a shared worker. History compares
the seven time series separately per engine, library and profile. It also
matches browser version and KDF work factor.

## Performance history

Run the benchmarks sequentially on an idle host. After the last run,
use the [history controller](../tools/benchmark_history.py):

```sh
python -m tools.benchmark_history
python -m tools.benchmark_history --kind browser --archive results/my-browser-history
python -m tools.benchmark_history --kind native --no-archive --strict
```

The default reads all four current JSON reports. Use `--kind native`,
`--kind crypto`, `--kind browser` or `--kind browser-crypto` for a single family. Recreate old crypto
reports once to include the new input digests. Local runs store snapshots in
`results/benchmark-archive/`. Reanalyzing a report cannot give it extra
weight. Use `--no-archive` for a busy machine or exploratory run.

- `results/benchmark-history.html` works offline. Filter by status, measurement,
  workload and search terms. Each chart shows earlier measurements followed
  by the current one. Points show timestamps, suite revisions and values.
- `results/benchmark-history.md` lists all comparisons in chronological order
  within each row. The job summary lists counts and up to 15 largest regressions.
- `results/benchmark-history.json` includes the matched run IDs, environments,
  values, baseline, absolute deviation and decision margin.
- `results/benchmark-snapshot.json` contains this run's compact metrics and
  provenance. No private keys, signed messages or timing arrays are needed.

The controller compares median latency and peak process RSS for native
conversions, median latency per signature stage and one process peak per
profile, browser signing and key exchange latency, and median latency and
final browser tree RSS for browser conversions.
Each implementation, provider, case, operation, engine and signature profile
has its own series. Changing the fixture digests, batch size, warm-ups, sample
count, CPU model, architecture or logical CPU count starts a separate baseline.
The comparisons also match the browser version, Rust compiler version, Node
major or .NET SDK major where applicable. Library and suite revisions remain
visible so that changes between commits can be investigated.

A series needs at least three earlier measurements. Up to ten contribute to
the baseline median. A possible regression requires an increase above **all**
of the following limits. An equivalent decrease is an improvement.

- 25% of the baseline median
- 0.1 ms for latency or 8 MiB for memory
- Three times the scaled median absolute deviation (MAD × 1.4826)

These are screening thresholds. Runner contention and JIT or GC behavior can
still move medians. Reproduce a warning on the same host before attributing
a change to a commit. Warnings are informational in CI and Nightly.
`--strict` makes regressions return exit code 1 after writing the reports.
Missing current measurements and incorrect conversions always fail.

### GitHub baselines

Each master build uploads a dedicated 90-day snapshot per workflow and OS.
The [artifact reader](../tools/benchmark_artifacts.py) uses the read-only
Actions token and GitHub CLI to match the ten most recent available snapshots
to earlier successful master runs of the same workflow. Pull requests can
compare with master but cannot contribute baselines. Reruns replace their
snapshot. The reader checks the run ID, attempt and commit and only reads the
expected JSON entry from the archive. CI, Nightly and local runs stay separate.
Unavailable history produces a warning. A new series shows `collecting`
until enough matching runs are available. Larger platform artifacts continue
to hold the raw results and reports for 14 days.
