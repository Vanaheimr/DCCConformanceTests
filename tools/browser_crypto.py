"""Exchange encrypted keys and time the public crypto APIs inside real browsers."""
import argparse
import hashlib
import json
import os
import statistics
import subprocess
from collections import defaultdict
from itertools import product
from pathlib import Path

from lxml import etree as ET

from suite.cli import content, run, validator
from suite.crypto import composite, signatures as sig
from tools import benchmarks, crypto_benchmarks as native
from tools.browser_benchmarks import ENGINES, PEERS

REPORT = Path("results/browser-crypto.json")
ITERATIONS = 1000  # Disposable keys only. Both library defaults remain 600,000.
PHASES = (*native.STAGES, "spki", "embedded", "wrong-password", "truncated-der", "wrong-profile", "changed-xml", "changed-cose")
FAILURES = {"initialization", "worker", "timeout", "browser"} | {
    f"{peer}/{stage}" for peer, stage in product(PEERS, PHASES)}


def different_profile(part):
    # RSA profiles share a key identifier. Use a different key family for those.
    for family in (tuple(sig.CLASSICAL)[:3], sig.EDDSA, sig.POST_QUANTUM, tuple(sig.HASH_ML),
                   sig.SLH, tuple(sig.HASH_SLH), tuple(composite.REGISTRY)):
        if part in family:
            return family[(family.index(part) + 1) % len(family)]
    if part in sig.RSA:
        return "ed25519"
    raise ValueError("Unknown algorithm")


def summarize(batch, samples):
    if not isinstance(batch, list) or len(batch) != samples:
        raise ValueError("Incomplete browser timings")
    for entry in batch:
        if (set(entry) != {"ns", "calls"} or type(entry["calls"]) is not int or not 1 <= entry["calls"] <= 128
                or type(entry["ns"]) is not int or entry["ns"] <= 0):
            raise ValueError("Invalid browser timing")
    result = benchmarks.timing_summary([round(e["ns"] / e["calls"]) for e in batch], samples)
    return dict(result, batches=batch)


def validate(response, engine, profile, samples, original, xsd, batches):
    if (set(response) != {"profile", "version", "timings", "proofs"} or response["profile"] != profile
            or not response["version"] or set(response["timings"]) != set(PEERS) or len(response["proofs"]) != 2):
        raise ValueError("Incomplete browser exchange")
    rows = []
    for (exporter, importer), proof in zip((PEERS, PEERS[::-1]), response["proofs"], strict=True):
        if (set(proof) != {"exporter", "importer", "rejected", "keys", "xml", "cose"}
                or (proof["exporter"], proof["importer"]) != (exporter, importer)
                or proof["rejected"] != 3 * len(profile.split("+")) + 2):
            raise ValueError("Missing import or signature controls")
        label = f"browser-private-keys/{engine}/{profile}/{exporter}-to-{importer}"
        evidence = {k: proof[k] for k in ("keys", "xml", "cose")}
        verified = native.public_proofs(profile, dict(evidence, times={}), original, xsd)
        for mode, value in verified.items():
            batches[sig.RUST, mode][label] = value
        times = response["timings"][exporter]
        if set(times) != set(native.STAGES):
            raise ValueError("Incomplete stage list")
        stages = {name: summarize(times[name], samples) for name in native.STAGES}
        rows.append(dict(name=label, engine=engine, browserVersion=response["version"], profile=profile,
                         peer=exporter, importer=importer, rejected=proof["rejected"], stages=stages))
    if response["proofs"][0]["keys"] == response["proofs"][1]["keys"]:
        raise ValueError("Directions must use independently generated keys")
    return rows


def benchmark(engines, profiles, warmup, samples):
    xsd = validator()
    xml = (native.VOLTAGE / "canonical.xml").read_text(encoding="utf-8")
    original = content(ET.fromstring(xml.encode()))
    jobs = [dict(profile=p, xml=xml, warmup=warmup, samples=samples, iterations=ITERATIONS,
                 policy=sig.private_key_policy(p), other=[different_profile(k) for k in p.split("+")])
            for p in profiles]
    rows = []
    for engine in engines:
        batches = defaultdict(dict)
        with subprocess.Popen(["node", "runners/browser-crypto.mjs"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL) as proc:
            try:
                proc.stdin.write(json.dumps(dict(engine=engine, jobs=jobs)).encode())
                proc.stdin.close()
                for profile in profiles:
                    phase = "runner"
                    try:
                        response = json.loads(proc.stdout.readline())
                        if "failed" in response:
                            if response["failed"] in FAILURES:
                                phase = response["failed"]
                            raise ValueError("Failed exchange")
                        phase = "public proofs and timings"
                        rows.extend(validate(response, engine, profile, samples, original, xsd, batches))
                    except Exception:
                        raise RuntimeError(f"Browser crypto failed for {engine}/{profile} ({phase})") from None
                    print(engine, profile, "both directions OK", flush=True)
                if proc.stdout.read() or proc.wait():
                    raise RuntimeError(f"Unexpected {engine} benchmark termination")
            finally:
                if proc.poll() is None:
                    proc.kill()
        if native.cross_check(batches, run) != len(profiles) * 4:
            raise ValueError("Missing native verification of browser proofs")
    return rows


def markdown(report, detailed=True):
    rows = report["rows"]
    expected = set(product(report["engines"], report["profiles"], PEERS))
    index = {(r["engine"], r["profile"], r["peer"]): r for r in rows}
    if not rows or len(rows) != len(expected) or set(index) != expected or report["crossChecks"] != len(rows) * 2:
        raise ValueError("Incomplete browser crypto matrix")
    lines = ["### Encrypted browser key exchange and signature benchmarks", "",
             f"{len(rows)} directed exchanges, {report['crossChecks']} public proofs authenticated again by native Rust.",
             f"PBKDF2 iterations per disposable key — {report['iterations']}. "
             f"Warm-ups — {report['warmup']}. Samples — {report['samples']}.",
             "Median milliseconds per operation by executing library. "
             "Import and signing use the opposite library's encrypted key.", "",
             "| Browser | Profile | Library | " + " | ".join(native.STAGES) + " |",
             "| --- | --- | --- |" + " ---: |" * len(native.STAGES)]
    for engine in report["engines"]:
        if len({r["browserVersion"] for r in rows if r["engine"] == engine}) != 1:
            raise ValueError("Browser version changed during exchange")
        for profile in report["profiles"] if detailed else [None]:
            for peer in PEERS:
                group = [index[engine, p, peer] for p in ([profile] if profile else report["profiles"])]
                cells = [statistics.median(r["stages"][stage]["medianNs"] for r in group) for stage in native.STAGES]
                lines.append(f"| {engine} | {profile or 'Median across profiles'} | {peer} | "
                             + " | ".join(f"{n / 1e6:.4f}" for n in cells) + " |")
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", choices=ENGINES)
    parser.add_argument("--extended", action="store_true", help="All 94 signature profiles")
    parser.add_argument("--profile", choices=native.profiles(True), action="append")
    parser.add_argument("--warmup", type=int, default=0)
    parser.add_argument("--samples", type=int, default=1)
    args = parser.parse_args()
    engines = (args.engine,) if args.engine else ENGINES
    profiles = args.profile or native.profiles(args.extended)
    if len(set(profiles)) != len(profiles) or not 0 <= args.warmup <= 20 or not 1 <= args.samples <= 50:
        parser.error("Use distinct profiles, 0–20 warm-ups and 1–50 samples")
    env = benchmarks.metadata()
    rows = benchmark(engines, profiles, args.warmup, args.samples)
    report = dict(version=1, environment=env, engines=engines, profiles=profiles, warmup=args.warmup,
                  samples=args.samples, iterations=ITERATIONS, rows=rows, crossChecks=len(rows)*2,
                  inputSha256=hashlib.sha256((native.VOLTAGE / "canonical.xml").read_bytes()).hexdigest(),
                  payloadSha256=hashlib.sha256((native.VOLTAGE / "certificate.cbor").read_bytes()).hexdigest())
    table = markdown(report)
    REPORT.parent.mkdir(exist_ok=True)
    REPORT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    REPORT.with_suffix(".md").write_text(table, encoding="utf-8")
    summary = markdown(report, detailed=False)
    print(summary)
    if path := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(path, "a", encoding="utf-8") as stream:
            stream.write(summary)


if __name__ == "__main__":
    main()
