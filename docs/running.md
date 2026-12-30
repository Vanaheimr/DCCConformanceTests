# Running the suite

[Documentation](README.md) · [Project overview](../README.md)

## Run locally

Follow the [setup instructions](../README.md#run-locally) to install the
toolchains, check out submodules and activate the Python environment.
Run all commands from the repository root. After a pull that changes submodule
URLs or revisions, synchronize them before rebuilding.

```sh
git submodule sync
git submodule update --init
python build.py
python -m unittest discover -s tests
python conformance.py --strict --export
```

The build installs Python dependencies, runs `npm ci` in each Node project,
type-checks the browser and Node adapters and builds the .NET and Rust adapters.
Cargo fetches the pinned [MetrologicalCBOR.RS](https://github.com/Vanaheimr/MetrologicalCBOR.RS)
revision. The .NET build passes the same absolute MetrologicalCBOR project path
to NuGet restore and compilation. CI isolates the NuGet cache to catch accidental
dependencies on locally published packages.

## Select a test or replay a failure

The default run covers all suites. Use the [suite index](README.md) to choose
one topic. Each command below runs independently.

```sh
python conformance.py --help
python conformance.py --suite xml --strict
python conformance.py --case beyond-js-integer --export
python conformance.py --suite generated --seed 340 --case 119 --strict
python conformance.py --suite composite --profile mldsa87-ed448-shake256
python conformance.py --suite metrology --extended --strict
python conformance.py --extended --strict --require-pq --export
```

`--extended` expands the test matrix on the current checkout. To replay a
Nightly failure, use the revisions in its report and the seed logged by
the workflow. `--require-pq` makes missing .NET ML-DSA support fatal and
requires the `dotnet` provider for the four core composite profiles.
Without this flag, unavailable .NET post-quantum groups appear under
`skipped`. Node and DCC.NET Portable still exercise the selected composite
profiles, and the classical profiles run in both directions.

## Read the report

Each completed run replaces `results/report.json`. Run one process at a time
and save the report before replaying a failure.

| Field | What to look for |
| --- | --- |
| `summary`, `revisions` | Scope, counts and exact submodule commits |
| `checks` | Named comparisons with status and failure details |
| `findings`, `upstreamDeviations` | Accepted differences and original PTB results before adaptations |
| `skipped` | Groups that could not run on this host |

Unexpected failures return a nonzero exit code. `--strict` also fails on known
deviations in the selected mode. To diagnose the original PTB behavior, run
`python conformance.py --suite xml --raw-ptb --strict`. This disables two
adaptations and currently exits nonzero. See the [findings](FINDINGS.md)
for individual cases and how to reproduce them.

## Run browser checks

`--export` writes inputs for the selected suites under `results/`, including
XML documents in `results/inputs/` and signed fixtures in `results/signatures/`.
For a full browser run, export the full default suite first.

```sh
node runners/node_modules/playwright/cli.js install chromium firefox webkit
python conformance.py --strict --export
node runners/browser.mjs
node runners/wasm.mjs
python -m tools.browser_packages
```

The [browser guide](browsers.md) describes the isolated consumers and how to
include the latest npm packages. Installing browsers and npm packages requires
network access. Certificate validation uses local schemas.

## GitHub Actions

- [CI](../.github/workflows/ci.yml) runs the pinned suite on Ubuntu 26.04 and Windows
  for pushes and pull requests to `master`.
  The Linux job uses `--require-pq`.
- [Nightly](../.github/workflows/nightly.yml) runs at 03:37 UTC on both platforms.
  It updates every submodule except the pinned PTB XSD to its remote
  default branch for that run and adds the full
  structural mutation matrix, 32 decimal scale cases, all 35 dual-hybrid profiles
  and the full composite provider matrix. Both Nightly jobs use `--require-pq`.

Each run resolves submodule commits once on Ubuntu and transfers them to both
test jobs as Git bundles. Windows needs no direct connection to the PTB GitLab
server. CI checks every pinned revision. Nightly checks the PTB XSD pin.
Both workflows support manual dispatch, run the adapted suite with `--strict`,
list the original PTB failures in the job summary and retain JSON reports
and XML inputs for 14 days.

### Diagnosing PTB GitLab connectivity

The `sources` job records Git connections to `gitlab1.ptb.de:443` during the
normal checkout. It sends no extra Git requests to PTB. After a failure,
open the affected **run attempt**, then inspect **Set up job** for the
runner's cloud, region and worker ID. The job summary and the
`ptb-connectivity-<attempt>` artifact contain the filtered report. The
workflow reserves time to publish it even when the checkout step hits
its 12-minute timeout. A cancelled runner may leave only the live log.

- `resolved_ips` records the runner's DNS snapshot. `transport` contains UTC
  events from [Git's curl trace](https://git-scm.com/docs/git#Documentation/git.txt-GITTRACECURL).
  The batch distinguishes pinned checkouts from Nightly updates and retries.
  A `trying` event identifies an attempted address. A `connected` event
  records a connection reported by curl. Parallel requests can interleave.
- `git_errors` contains the original PTB connection errors and their UTC
  arrival times on stderr. Git can buffer these lines during parallel clones.
  Use the trace for connection timing and the Git error for the repository URL.
- On GitHub-hosted runners, `egress_at_ipify` records the public address seen
  by [ipify](https://www.ipify.org/) for each resolved address family when
  available. These HTTPS lookups send no repository data. The route and NAT
  address seen by PTB may differ. Only PTB can confirm the source at its edge.

The [diagnostic script](../tools/ptb_diagnostics.py) exports only selected events.
Raw traces stay in the runner's temporary directory. Headers, cookies,
query strings and response bodies are excluded from the artifact. Missing
diagnostic data does not change checkout success or failure.
