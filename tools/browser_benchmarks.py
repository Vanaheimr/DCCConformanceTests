"""Measure the public DCC.RS WebAssembly and DCC.TS APIs in real browsers."""
import argparse
import base64
import json
import os
from itertools import product
from pathlib import Path

import psutil

from tools import benchmarks as native

ENGINES = ("chromium", "firefox", "webkit")
PEERS = ("DCC.RS", "DCC.TS")
OPERATIONS = (*native.OPERATIONS[:3], "mcbor-xml-mcbor")
REPORT = Path("results/browser-benchmarks.json")


def browser_memory(pid):
    # esbuild has stopped. Only Playwright's browser tree remains below Node.
    sizes = []
    for process in psutil.Process(pid).children(recursive=True):
        try:
            sizes.append(process.memory_info().rss)
        except psutil.NoSuchProcess:
            continue
    if not sum(sizes):
        raise ValueError("Missing browser working sets")
    return dict(processes=len(sizes), rssBytes=sum(sizes))


def summarize(result, readings, samples, batch, expected, peer):
    if base64.b64decode(result["output"], validate=True) != expected:
        raise ValueError("Browser output differs from independent reference")
    times = result["durationsNs"]
    native.timing_summary(times, samples)
    stats = native.timing_summary([round(t / batch) for t in times], samples)
    stats["documentsPerSecond"] = stats.pop("operationsPerSecond")
    start, end = readings
    if not result["version"] or any(r["processes"] <= 0 or r["rssBytes"] <= 0 for r in readings):
        raise ValueError("Missing browser version or working sets")
    if peer == "DCC.RS":
        if not 0 < result["wasmStartBytes"] <= result["wasmEndBytes"]:
            raise ValueError("Invalid WebAssembly linear memory")
        stats.update(wasmStartBytes=result["wasmStartBytes"], wasmEndBytes=result["wasmEndBytes"])
    return dict(stats, batch=batch, durationsNs=times, browserVersion=result["version"],
                startProcesses=start["processes"], endProcesses=end["processes"],
                startRssBytes=start["rssBytes"], endRssBytes=end["rssBytes"])


def benchmark(cases, operations, engines, warmup, samples):
    for info, source, expected in native.workloads(cases, operations):
        batch = 16 if info["case"] == "voltage" else 2
        for engine, peer in product(engines, PEERS):
            request = dict(engine=engine, peer=peer, operation=info["operation"], input=source,
                           warmup=warmup, samples=samples, batch=batch)
            try:
                result, readings = native.measure(["node", "runners/browser-benchmark.mjs"], request,
                                                  timeout=180, read_memory=browser_memory)
                row = summarize(result, readings, samples, batch, expected, peer)
            except Exception as exc:
                raise RuntimeError(f"{engine} {peer} {info['case']} {info['operation']}: {exc}") from exc
            yield dict(info, engine=engine, peer=peer, **row)


def markdown(report):
    lines = ["### Browser conversion benchmarks", "",
             f"{report['warmup']} warm-up and {report['samples']} timed batches per fresh browser.",
             "Median / p95 ms per document · final browser tree RSS in MiB. Ratios above 1 favor Rust.", "",
             "| Browser | Case | Conversion | DCC.RS Wasm | DCC.TS | TS / Rust median |",
             "| --- | --- | --- | ---: | ---: | ---: |"]
    index = {(r["engine"], r["case"], r["operation"], r["peer"]): r for r in report["rows"]}
    if len(index) != len(report["rows"]):
        raise ValueError("Duplicate browser results")
    versions = {}
    for key in product(report["engines"], report["cases"], report["operations"]):
        pair = [index.pop((*key, peer)) for peer in PEERS]
        for row in pair:
            if versions.setdefault(key[0], row["browserVersion"]) != row["browserVersion"]:
                raise ValueError("Browser changed during benchmark")
        cells = [f"{r['medianNs']/1e6:.3f} / {r['p95Ns']/1e6:.3f} · {r['endRssBytes']/2**20:.1f}" for r in pair]
        ratio = pair[1]["medianNs"] / pair[0]["medianNs"]
        lines.append(f"| {key[0]} | {key[1]} | {key[2].replace('-', ' → ')} | "
                     + " | ".join(cells) + f" | {ratio:.2f}× |")
    if index:
        raise ValueError("Unexpected or duplicate browser results")
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--extended", action="store_true")
    parser.add_argument("--engine", choices=ENGINES)
    parser.add_argument("--case", choices=native.EXTENDED)
    parser.add_argument("--operation", choices=OPERATIONS)
    parser.add_argument("--warmup", type=int)
    parser.add_argument("--samples", type=int)
    args = parser.parse_args()
    cases = (args.case,) if args.case else (native.EXTENDED if args.extended else native.CORE)
    operations = (args.operation,) if args.operation else OPERATIONS
    engines = (args.engine,) if args.engine else ENGINES
    warmup = args.warmup if args.warmup is not None else (5 if args.extended else 3)
    samples = args.samples if args.samples is not None else (20 if args.extended else 10)
    if not 1 <= warmup <= 100 or not 1 <= samples <= 100:
        parser.error("Use 1 to 100 warm-ups and samples each")
    report = dict(version=1, environment=native.metadata(), cases=cases, operations=operations,
                  engines=engines, warmup=warmup, samples=samples, rows=[])
    for row in benchmark(cases, operations, engines, warmup, samples):
        report["rows"].append(row)
        print(row["case"], row["operation"], row["engine"], row["peer"], "OK", flush=True)
    table = markdown(report)
    REPORT.parent.mkdir(exist_ok=True)
    REPORT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    REPORT.with_suffix(".md").write_text(table, encoding="utf-8")
    print(table)
    if path := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(path, "a", encoding="utf-8") as stream:
            stream.write(table)


if __name__ == "__main__":
    main()
