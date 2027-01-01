"""Compare native DCC converters in fresh processes. Run from the repository root."""
import argparse
import base64
import hashlib
import json
import math
import os
import platform
import statistics
import subprocess
import sys
import threading
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from lxml import etree as ET

from suite import golden, rust_suite
from suite.cli import RUNNERS, validator

COMMANDS = {
    "DCC.RS": [str(rust_suite.executable()), "--benchmark"],
    "DCC.NET": [*RUNNERS["DCC.NET"], "--benchmark"],
    "DCC.TS": ["node", "runners/benchmark.mjs"],
}
OPERATIONS = ("xml-xml", "xml-mcbor", "mcbor-xml", "mcbor-mcbor")
CORE = ("voltage", "calibration-curve")
EXTENDED = (*CORE, "covariance", "series-3000", "attachment-256k")
REPORT = Path("results/benchmarks.json")


def replace_once(data, before, after):
    if data.count(before) != 1:
        raise ValueError("Expected a unique benchmark fixture anchor")
    return data.replace(before, after, 1)


def fixture(name):
    """Expand one field in each frozen representation without consulting a runner."""
    base = {"series-3000": "xml-list", "attachment-256k": "attachment"}.get(name, name)
    root = golden.ROOT / base
    xml, canonical, binary = ((root / path).read_bytes() for path in
                              ("input.xml", "canonical.xml", "certificate.cbor"))
    if name == "series-3000":
        original = "0.00 400.00 800.00"
        series = [f"{i // 100}.{i % 100:02d}" for i in range(3000)]
        before, after = original.encode(), " ".join(series).encode()
        old, new = list(map(Decimal, original.split())), list(map(Decimal, series))
    elif name == "attachment-256k":
        old, new = bytes.fromhex("000102fdfeff"), bytes(range(256)) * 1024
        before, after = base64.b64encode(old), base64.b64encode(new)
    else:
        return xml, canonical, binary
    return (replace_once(xml, before, after), replace_once(canonical, before, after),
            replace_once(binary, golden.encode(old), golden.encode(new)))


def windows_memory(pid):
    import ctypes as c
    from ctypes import wintypes as w

    class Counters(c.Structure):
        _fields_ = [("cb", w.DWORD), ("faults", w.DWORD), ("peak", c.c_size_t),
                    ("workingSet", c.c_size_t), ("other", c.c_size_t * 6)]

    kernel = c.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
    kernel.OpenProcess.restype = w.HANDLE
    kernel.CloseHandle.argtypes = [w.HANDLE]
    kernel.K32GetProcessMemoryInfo.argtypes = [w.HANDLE, c.POINTER(Counters), w.DWORD]
    handle = kernel.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        raise c.WinError(c.get_last_error())
    try:
        counters = Counters()
        counters.cb = c.sizeof(counters)
        if not kernel.K32GetProcessMemoryInfo(handle, c.byref(counters), counters.cb):
            raise c.WinError(c.get_last_error())
        return counters.workingSet, counters.peak
    finally:
        kernel.CloseHandle(handle)


def linux_memory(status):
    values = {}
    for line in status.splitlines():
        if line.startswith(("VmRSS:", "VmHWM:")):
            key, number, unit = line.split()
            if unit != "kB":
                raise ValueError("Unexpected /proc memory unit")
            values[key] = int(number) * 1024
    return values["VmRSS:"], values["VmHWM:"]


def memory(pid):
    if sys.platform == "win32":
        return windows_memory(pid)
    if sys.platform.startswith("linux"):
        return linux_memory(Path(f"/proc/{pid}/status").read_text())
    raise RuntimeError("Process working set measurements require Windows or Linux")


def measure(command, request, timeout=120, *, stderr=None, read_memory=memory):
    # Both samples are OS counters, independent of allocator and collection policy.
    # Do not let response encoding and transport inflate the high-water mark.
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=stderr) as proc:
        timer = threading.Timer(timeout, proc.kill)
        timer.start()
        try:
            proc.stdin.write(json.dumps(request).encode() + b"\n")
            readings = []
            for phase in (b"ready", b"done"):
                proc.stdin.flush()
                if proc.stdout.readline().strip() != phase:
                    raise RuntimeError(f"Runner did not reach {phase.decode()} within {timeout}s")
                readings.append(read_memory(proc.pid))
                proc.stdin.write(b"\n")
            output, _ = proc.communicate()
            if proc.returncode:
                raise subprocess.CalledProcessError(proc.returncode, command)
            return json.loads(output), readings
        finally:
            timer.cancel()
            if proc.poll() is None:
                proc.kill()


def summarize(response, readings, samples, expected):
    if base64.b64decode(response["output"], validate=True) != expected:
        raise ValueError("Converted bytes differ from independent reference")
    summary = timing_summary(response["samplesNs"], samples)
    summary["documentsPerSecond"] = summary.pop("operationsPerSecond")
    return summary | memory_summary(readings)


def timing_summary(times, samples):
    if not isinstance(times, list) or len(times) != samples or not all(type(t) is int and t > 0 for t in times):
        raise ValueError("Missing or invalid timing samples")
    return dict(samplesNs=times, medianNs=statistics.median(times),
                p95Ns=sorted(times)[math.ceil(samples * .95) - 1],
                operationsPerSecond=1e9 * samples / sum(times))


def memory_summary(readings):
    (start, initial_peak), (end, peak) = readings
    if not (0 < start <= initial_peak <= peak and 0 < end <= peak):
        raise ValueError("Inconsistent process memory counters")
    return dict(startRssBytes=start, endRssBytes=end, initialPeakRssBytes=initial_peak,
                peakRssBytes=peak, peakGrowthBytes=peak - initial_peak)


def workloads(cases, operations):
    xsd = validator()
    for case in cases:
        xml, canonical, binary = fixture(case)
        for document in (xml, canonical):
            if not xsd.validate_tree(ET.fromstring(document)).is_valid:
                raise ValueError(f"{case}: invalid benchmark reference")
        for operation in operations:
            source = xml if operation.startswith("xml-") else binary
            expected = canonical if operation.endswith("-xml") else binary
            info = dict(case=case, operation=operation, inputBytes=len(source), outputBytes=len(expected),
                        inputSha256=hashlib.sha256(source).hexdigest(), outputSha256=hashlib.sha256(expected).hexdigest())
            yield info, base64.b64encode(source).decode("ascii"), expected


def benchmark(cases, operations, warmup, samples):
    for info, source, expected in workloads(cases, operations):
        request = dict(operation=info["operation"], input=source, warmup=warmup, samples=samples)
        for peer, command in COMMANDS.items():
            try:
                result = summarize(*measure(command, request), samples, expected)
            except Exception as exc:
                raise RuntimeError(f"{info['case']} {info['operation']} {peer}: {exc}") from exc
            yield dict(info, peer=peer, **result)


def metadata():
    def output(*cmd):
        return subprocess.check_output(cmd, encoding="utf-8").strip()

    revisions = {name: output("git", "-C", f"libs/{name}", "rev-parse", "HEAD") for name in COMMANDS}
    cpu = platform.processor()
    if sys.platform.startswith("linux"):
        cpu = next((line.split(":", 1)[1].strip() for line in Path("/proc/cpuinfo").read_text().splitlines()
                    if line.startswith("model name")), cpu)
    return dict(cpu=cpu, utc=datetime.now(timezone.utc).isoformat(), system=platform.platform(),
                machine=platform.machine(), logicalCpus=os.cpu_count(), python=platform.python_version(),
                node=output("node", "--version"), dotnetSdk=output("dotnet", "--version"),
                rustc=output("rustc", "--version"), suite=output("git", "rev-parse", "HEAD"),
                revisions=revisions)


def markdown(report):
    """Render one line per scenario with the same units for all three peers."""
    lines = ["### DCC conversion benchmarks", "",
             f"{report['warmup']} warm-ups and {report['samples']} measured conversions per fresh process.",
             "Each cell shows median / p95 in ms and peak resident memory in MiB. Lower is better.",
             "Timings are informational. Every conversion must match the reference bytes.", "",
             "| Case | Conversion | " + " | ".join(COMMANDS) + " |",
             "| --- | --- | ---: | ---: | ---: |"]
    index = {(r["case"], r["operation"], r["peer"]): r for r in report["rows"]}
    for name in report["cases"]:
        for operation in report["operations"]:
            cells = []
            for peer in COMMANDS:
                row = index.pop((name, operation, peer))
                cells.append(f"{row['medianNs']/1e6:.3f} / {row['p95Ns']/1e6:.3f} · {row['peakRssBytes']/2**20:.1f}")
            lines.append(f"| {name} | {operation.replace('-', ' → ')} | " + " | ".join(cells) + " |")
    if index or len(report["rows"]) != len(report["cases"]) * len(report["operations"]) * len(COMMANDS):
        raise ValueError("Unexpected or duplicate benchmark results")
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--extended", action="store_true", help="Nightly workloads and sample counts")
    parser.add_argument("--case", choices=EXTENDED)
    parser.add_argument("--operation", choices=OPERATIONS)
    parser.add_argument("--warmup", type=int)
    parser.add_argument("--samples", type=int)
    args = parser.parse_args()
    cases = (args.case,) if args.case else (EXTENDED if args.extended else CORE)
    operations = (args.operation,) if args.operation else OPERATIONS
    warmup = args.warmup if args.warmup is not None else (15 if args.extended else 5)
    samples = args.samples if args.samples is not None else (60 if args.extended else 20)
    if not 1 <= warmup <= 1000 or not 1 <= samples <= 1000:
        parser.error("Use 1 to 1000 warm-ups and samples each")
    report = dict(version=1, environment=metadata(), cases=cases, operations=operations,
                  warmup=warmup, samples=samples, rows=[])
    REPORT.parent.mkdir(exist_ok=True)
    for row in benchmark(cases, operations, warmup, samples):
        report["rows"].append(row)
        print(row["case"], row["operation"], row["peer"], "OK", flush=True)
    summary = markdown(report)
    REPORT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    REPORT.with_suffix(".md").write_text(summary, encoding="utf-8")
    print(summary)
    if path := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(path, "a", encoding="utf-8") as stream:
            stream.write(summary)


if __name__ == "__main__":
    main()
