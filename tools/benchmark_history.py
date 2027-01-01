"""Track like-for-like latency and memory changes across successful benchmark runs."""
import argparse
import hashlib
import json
import math
import os
import statistics
from collections import Counter
from datetime import datetime
from pathlib import Path

from tools import benchmark_artifacts as artifacts
from tools import benchmarks, browser_benchmarks, browser_crypto, crypto_benchmarks

WRITERS = {"native": benchmarks, "crypto": crypto_benchmarks, "browser": browser_benchmarks,
           "browser-crypto": browser_crypto}
FILES = {kind: writer.REPORT for kind, writer in WRITERS.items()}
WINDOW = 10
MIN_RUNS = 3
# Relative cost, absolute cost, and historical noise must all be exceeded.
FLOORS = {"medianNs": 100_000, "peakRssBytes": 8 * 2**20, "endRssBytes": 8 * 2**20}


def fingerprint(fields):
    return hashlib.sha256(json.dumps(fields, sort_keys=True).encode()).hexdigest()


def series(kind, report):
    """Keep provenance, never signature material or raw process output."""
    env = report["environment"]
    if report["version"] != 1 or not report["rows"]:
        raise ValueError(f"Unknown or empty {kind} report")
    if kind == "crypto" and (report["crossChecks"] != 12 * len(report["profiles"])
                             or not report.get("inputSha256") or not report.get("payloadSha256")):
        raise ValueError("Missing proof checks or fixture hashes. Re-run tools.crypto_benchmarks.")
    # Reuse each writer's matrix checks.
    WRITERS[kind].markdown(report)
    common = [report["version"], report["warmup"], report["samples"], env["machine"],
              env["logicalCpus"], env.get("cpu"), env["system"].split("-")[0]]
    points = {}

    def add(name, metric, value, context):
        key = f"{name} / {metric}"
        if key in points or not valid(value):
            raise ValueError(f"Duplicate or invalid measurement {key}")
        points[key] = [context, value]

    def latency(name, stats, context):
        checked = benchmarks.timing_summary(stats["samplesNs"], report["samples"])
        if checked["medianNs"] != stats["medianNs"]:
            raise ValueError(f"Inconsistent median for {name}")
        add(name, "medianNs", checked["medianNs"], context)

    for row in report["rows"]:
        peer = row["peer"]
        runtime = {"DCC.TS": env["node"].split(".")[0], "DCC.NET": env["dotnetSdk"].split(".")[0],
                   "DCC.RS": env["rustc"].split(" (")[0]}[peer]
        runner = row.get("runner", peer)
        if kind in ("crypto", "browser-crypto"):
            name = f"{runner} / {row['profile']}"
            if kind == "browser-crypto":
                name = f"{row['engine']} / {name}"
                runtime = [row["browserVersion"], env["rustc"].split(" (")[0], report["iterations"]]
            context = fingerprint([common, runtime, report["inputSha256"], report["payloadSha256"]])
            for stage in crypto_benchmarks.STAGES:
                latency(f"{name} / {stage}", row["stages"][stage], context)
        else:
            name = f"{peer} / {row['case']} / {row['operation']}"
            if kind == "browser":
                name = f"{row['engine']} / {name}"
                runtime = [row["browserVersion"], runtime if peer == "DCC.RS" else None, row["batch"]]
            context = fingerprint([common, runtime, row["inputSha256"], row["outputSha256"]])
            latency(name, row, context)
        if kind == "browser-crypto":
            # Both libraries share a worker. Its RSS cannot be attributed to either peer.
            continue
        memory = "endRssBytes" if kind == "browser" else "peakRssBytes"
        add(name, memory, row[memory], context)
    return dict(environment=env, warmup=report["warmup"], samples=report["samples"], points=points)


def valid(value):
    return type(value) in (float, int) and math.isfinite(value) and value > 0


def evaluate(metric, current, previous):
    if len(previous) < MIN_RUNS:
        return dict(status="collecting")
    baseline = statistics.median(previous)
    mad = statistics.median(abs(x - baseline) for x in previous)
    margin = max(baseline * .25, FLOORS[metric], 3 * 1.4826 * mad)
    change = current - baseline
    status = "regression" if change > margin else "improvement" if -change > margin else "stable"
    return dict(status=status, baseline=baseline, mad=mad, margin=margin, changePercent=100 * change / baseline)


def history(current, snapshots, warnings):
    groups = {}
    for snap in snapshots:
        try:
            if snap["version"] != 1 or (snap["scope"], snap["platform"]) != (current["scope"], current["platform"]):
                continue
            if snap["run"] == current["run"]:
                continue
            if not isinstance(snap["run"], str):
                raise ValueError("Invalid run")
            pending = {}
            for kind, group in snap["groups"].items():
                utc = datetime.fromisoformat(group["environment"]["utc"])
                if not utc.tzinfo or not all(isinstance(key, str) and valid(value)
                                              for key, value in group["points"].values()):
                    raise ValueError("Invalid history")
                pending[kind] = (utc, group)
            for kind, (utc, group) in pending.items():
                groups.setdefault(kind, {})[utc] = (snap["run"], group)
        except (KeyError, ValueError, TypeError, AttributeError, OverflowError):
            warnings.append("Discarded invalid benchmark history")
    rows = []
    runs = {current["run"]: {k: g["environment"] for k, g in current["groups"].items()}}
    for kind, group in current["groups"].items():
        now = datetime.fromisoformat(group["environment"]["utc"])
        sources = sorted(groups.get(kind, {}).items(), reverse=True)
        for label, (context, value) in group["points"].items():
            metric = label.split(" / ")[-1]
            prior = []
            for utc, (run, previous) in sources:
                point = previous["points"].get(label)
                if utc >= now or not point or point[0] != context:
                    continue
                prior.append(dict(run=run, value=point[1]))
                runs.setdefault(run, {})[kind] = previous["environment"]
                if len(prior) == WINDOW:
                    break
            prior.reverse()
            result = evaluate(metric, value, [p["value"] for p in prior])
            rows.append(dict(group=kind, label=label, metric=metric, current=value, history=prior, **result))
    return dict(version=1, scope=current["scope"], platform=current["platform"], run=current["run"],
                counts=dict(Counter(r["status"] for r in rows)), warnings=warnings, runs=runs, rows=rows)


def markdown(report, *, detailed=False):
    counts = report["counts"]
    lines = ["### Benchmark history", "",
             f"{counts.get('regression', 0)} possible regressions, {counts.get('improvement', 0)} improvements, "
             f"{counts.get('stable', 0)} stable, {counts.get('collecting', 0)} collecting a baseline.",
             "Changes compare the latest result with the median of 3–10 matching earlier runs. "
             "Lower is better. Memory is process peak RSS for native code and final tree RSS for browsers.", ""]
    lines.extend(f"- {warning}" for warning in report["warnings"])
    rows = sorted(report["rows"], key=lambda r: r.get("changePercent", 0), reverse=True)
    if not detailed:
        rows = [r for r in rows if r["status"] == "regression"][:15]
    if rows:
        lines.extend(["", "| Group | Measurement | Unit | Earlier runs (oldest first) | Baseline | Now | Change | Result |",
                      "| --- | --- | --- | --- | ---: | ---: | ---: | --- |"])
    for row in rows:
        unit, factor = ("ms", 1e6) if row["metric"] == "medianNs" else ("MiB", 2**20)
        earlier = " → ".join(f"{p['value']/factor:.3f}" for p in row["history"]) or "—"
        baseline = f"{row['baseline']/factor:.3f}" if "baseline" in row else "—"
        change = f"{row['changePercent']:+.1f}%" if "changePercent" in row else "—"
        lines.append(f"| {row['group']} | {row['label']} | {unit} | {earlier} | {baseline} | "
                     f"{row['current']/factor:.3f} | {change} | {row['status']} |")
    return "\n".join(lines) + "\n"


def dashboard(report):
    template = Path(__file__).with_suffix(".html").read_text(encoding="utf-8")
    payload = json.dumps(report, separators=(",", ":"), allow_nan=False).replace("<", "\\u003c")
    return template.replace("<!-- report -->", payload)


def local_snapshots(directory, warnings):
    for path in directory.glob("*.json"):
        try:
            yield json.loads(path.read_bytes())
        except (OSError, ValueError):
            warnings.append("Unreadable local history file")


def save(path, data):
    path.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--github", choices=("ci", "nightly"), help="Read successful master artifacts")
    parser.add_argument("--platform", help="GitHub job matrix OS")
    parser.add_argument("--kind", choices=FILES, help="Local report to analyze in isolation")
    parser.add_argument("--archive", type=Path, default=Path("results/benchmark-archive"))
    parser.add_argument("--no-archive", action="store_true", help="Exclude this local run from future baselines")
    parser.add_argument("--strict", action="store_true", help="Fail on a detected regression")
    args = parser.parse_args()
    if args.github and (args.kind or args.no_archive or not args.platform):
        parser.error("GitHub analysis requires --platform and all four reports")
    groups = {k: series(k, json.loads(path.read_bytes())) for k, path in FILES.items() if not args.kind or k == args.kind}
    local_id = fingerprint({k: g["environment"]["utc"] for k, g in groups.items()})
    current = dict(version=1, groups=groups, scope=args.github or "local",
                   platform=args.platform or next(iter(groups.values()))["environment"]["system"],
                   run=os.environ["GITHUB_RUN_ID"] if args.github else local_id,
                   sha=os.environ.get("GITHUB_SHA"), attempt=os.environ.get("GITHUB_RUN_ATTEMPT"))
    warnings = []
    if args.github:
        snapshots = artifacts.previous(args.github, args.platform, WINDOW, warnings)
    else:
        snapshots = local_snapshots(args.archive, warnings)
    result = history(current, snapshots, warnings)
    save(Path("results") / artifacts.SNAPSHOT, current)
    save(Path("results/benchmark-history.json"), result)
    Path("results/benchmark-history.md").write_text(markdown(result, detailed=True), encoding="utf-8")
    Path("results/benchmark-history.html").write_text(dashboard(result), encoding="utf-8")
    if not args.github and not args.no_archive:
        args.archive.mkdir(exist_ok=True, parents=True)
        save(args.archive / f"{local_id}.json", current)
    summary = markdown(result)
    print(summary)
    if path := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(path, "a", encoding="utf-8") as stream:
            stream.write(summary)
        for warning in warnings:
            print(f"::warning::{warning}")
        if count := result["counts"].get("regression"):
            print(f"::warning::{count} possible performance regressions. See benchmark-history.md.")
    if args.strict and result["counts"].get("regression"):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
