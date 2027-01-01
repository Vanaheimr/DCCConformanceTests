# Native performance and memory benchmarks

[Suite guide](README.md) · [Running the suite](running.md) · [Binary profile](MCBOR-DCC.md)

After `python build.py`, run the [benchmark controller](../tools/benchmarks.py)
on Windows or Linux with the Python environment active. Keep other workloads idle.

```sh
python -m tools.benchmarks
python -m tools.benchmarks --extended
python -m tools.benchmarks --case series-3000 --operation xml-mcbor --warmup 20 --samples 100
```

Each invocation compares the release builds of [DCC.RS](../runners/rust/src/benchmark.rs)
and [DCC.NET](../runners/net/Benchmark.cs) with [DCC.TS on Node.js](../runners/benchmark.mjs).
Browser engines and WebAssembly are outside this comparison.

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
