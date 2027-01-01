"""Whole-document XMLDSig and COSE benchmarks with fresh, process-local keys."""
import argparse
import base64
import hashlib
import json
import os
import statistics
import subprocess
from collections import defaultdict
from pathlib import Path

from lxml import etree as ET

from suite import golden, rust_suite
from suite.cli import RUNNERS, content, run, validator
from suite.crypto import composite, private_cose, signatures as sig
from tools.benchmarks import measure, memory_summary, metadata, timing_summary

STAGES = ("generate", "export", "import", "xmlSign", "xmlVerify", "coseSign", "coseVerify")
PEERS = (sig.RUST, sig.NET, sig.LIBRARY)
REPORT = Path("results/crypto-benchmarks.json")
VOLTAGE = golden.ROOT / "voltage"


def profiles(extended):
    return (*sig.standalone(extended), *sig.hybrids(extended), *composite.profiles(extended))


def provider(profile, capabilities):
    # Choose one .NET provider per profile. R21 separately exercises all providers.
    support = next(iter(capabilities.values()))
    if profile in composite.REGISTRY:
        if capabilities[profile]["dotnet"]:
            return sig.NET
        if not capabilities[profile]["portable"]:
            raise ValueError(f"No .NET provider for {profile}")
        return sig.PORTABLE
    if profile in sig.SLH or profile in sig.HASH_SLH:
        return sig.NET if support["slh"] else sig.PORTABLE
    if not support["adapter"] and (profile in sig.POST_QUANTUM or "+" in profile):
        raise ValueError("Platform ML-DSA is required")
    if profile in sig.HASH_ML and not support["adapter"]:
        return sig.PORTABLE
    return sig.NET


def command(peer):
    if peer == sig.RUST:
        return [str(rust_suite.executable()), "--crypto-benchmark"]
    if peer == sig.LIBRARY:
        return ["node", "runners/crypto-benchmark.mjs"]
    if peer not in (sig.NET, sig.PORTABLE):
        raise ValueError("Unknown runner")
    return [*RUNNERS[sig.NET], "--crypto-benchmark"] + (["--portable"] if peer == sig.PORTABLE else [])


def public_proofs(profile, response, original, xsd):
    """Check the final sample independently before sharing public evidence with other peers."""
    if set(response) != {"times", "keys", "xml", "cose"}:
        raise ValueError("Unexpected benchmark response fields")
    parts = profile.split("+")
    keys = response["keys"]
    xml = response["xml"]
    wire = base64.b64decode(response["cose"], validate=True)
    parsed = ET.fromstring(xml.encode())
    blocks = parsed.findall(sig.DS + "Signature")
    if len(keys) != len(parts) or len(blocks) != len(parts) or not xsd.validate_tree(parsed).is_valid:
        raise ValueError("Wrong keys, signature count or XML schema")
    for block in blocks:
        parsed.remove(block)
    if content(parsed) != original:
        raise ValueError("XMLDSig changed the source certificate")
    _, payload, signers = golden.cose_parts(wire)
    if payload != (VOLTAGE / "certificate.cbor").read_bytes():
        raise ValueError("Signed mCBOR bytes changed")
    for part, key, signer in zip(parts, keys, signers, strict=True):
        private_cose.check_signer(signer, part, key)
    common = dict(keys=keys, profile=profile, policy=sig.private_key_policy(profile))
    return {"--verify": json.dumps(dict(common, xml=xml)),
            "--mcbor-verify": json.dumps(dict(common, hex=wire.hex()))}


def cross_check(batches, runner):
    count = 0
    for (peer, mode), requests in batches.items():
        answers = runner(peer, requests, mode)
        for label in requests:
            result = answers.get(label, {})
            if result.get("valid") is not True or result.get("authenticated") is not True:
                raise ValueError(f"{label} {mode} rejected by {peer}")
            count += 1
    return count


def benchmark(selected, warmup, samples):
    capabilities = run(sig.NET, dict.fromkeys(composite.REGISTRY, ""), "--providers")
    xml = (VOLTAGE / "canonical.xml").read_text(encoding="utf-8")
    original = content(ET.fromstring(xml.encode()))
    xsd = validator()
    batches = defaultdict(dict)
    rows = []
    for profile in selected:
        peers = (sig.RUST, provider(profile, capabilities), sig.LIBRARY)
        request = dict(profile=profile, policy=sig.private_key_policy(profile), xml=xml, warmup=warmup, samples=samples)
        for peer in peers:
            phase = "runner"
            try:
                response, memory = measure(command(peer), request, timeout=300, stderr=subprocess.DEVNULL)
                phase = "timing samples"
                if set(response["times"]) != set(STAGES):
                    raise ValueError("Incomplete benchmark stages")
                times = {stage: timing_summary(response["times"][stage], samples) for stage in STAGES}
                phase = "public proofs"
                proofs = public_proofs(profile, response, original, xsd)
                for other in peers:
                    if other != peer:
                        for mode, proof in proofs.items():
                            batches[other, mode][f"{peer}/{profile}"] = proof
                phase = "process memory"
                rows.append(dict(profile=profile, peer=sig.NET if peer == sig.PORTABLE else peer,
                                 runner=peer, stages=times, **memory_summary(memory)))
            except Exception:
                # A failed runner may have been handling private key material.
                raise RuntimeError(f"Benchmark failed for {profile} on {peer} ({phase})") from None
        print(profile, "measured", flush=True)
    count = cross_check(batches, run)
    if count != len(selected) * 12:
        raise ValueError("Incomplete cross-verification")
    return rows, count


def markdown(report, detailed=True):
    rows = report["rows"]
    index = {(r["profile"], r["peer"]): r for r in rows}
    expected = {(p, peer) for p in report["profiles"] for peer in PEERS}
    if set(index) != expected or len(rows) != len(expected):
        raise ValueError("Incomplete or duplicated crypto measurements")
    lines = ["### Signature benchmarks", "",
             f"Measured {len(report['profiles'])} × 3 profile and implementation pairs "
             f"(warm-up × {report['warmup']}, timed × {report['samples']}). "
             f"Peers authenticated {report['crossChecks']} proofs.",
             "Times in ms. Peak process memory in MiB. Full per-profile results in the platform artifact.", "",
             "| " + ("Profile" if detailed else "Scope") + " | Runner | " + " | ".join(STAGES) + " | Peak |",
             "| --- | --- |" + " ---: |" * (len(STAGES) + 1)]
    for profile in report["profiles"] if detailed else [None]:
        for peer in PEERS:
            batch = [index[profile, peer]] if profile else [row for row in rows if row["peer"] == peer]
            label = batch[0]["runner"] if profile else peer
            values = [statistics.median(r["stages"][stage]["medianNs"] for r in batch) / 1e6 for stage in STAGES]
            peak = max(r["peakRssBytes"] for r in batch) / 2**20
            times = " | ".join(f"{t:.4f}" for t in values)
            lines.append(f"| {profile or 'Median across profiles'} | {label} | {times} | {peak:.1f} |")
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--extended", action="store_true", help="All 94 signature profiles")
    parser.add_argument("--profile", choices=profiles(True), help="Measure just this profile")
    parser.add_argument("--warmup", type=int, default=1)
    parser.add_argument("--samples", type=int, default=3)
    args = parser.parse_args()
    if not 0 <= args.warmup <= 100 or not 1 <= args.samples <= 100:
        parser.error("Use 0–100 warm-ups and 1–100 samples")
    selected = (args.profile,) if args.profile else profiles(args.extended)
    environment = metadata()
    rows, checks = benchmark(selected, args.warmup, args.samples)
    report = dict(version=1, environment=environment, profiles=selected, warmup=args.warmup,
                  samples=args.samples, rows=rows, crossChecks=checks,
                  inputSha256=hashlib.sha256((VOLTAGE / "canonical.xml").read_bytes()).hexdigest(),
                  payloadSha256=hashlib.sha256((VOLTAGE / "certificate.cbor").read_bytes()).hexdigest())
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
