"""Record a GitHub-hosted runner's PTB checkout, without exporting raw Git traces."""
import argparse
from datetime import datetime, timedelta, timezone
import ipaddress
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys

HOST = "gitlab1.ptb.de"
REPOS = ("d-ptb/dcc/development/dcc-js.git", "d-ptb/dcc/dcclib.git", "d-ptb/dcc/xsd-dcc.git")
URLS = [f"https://{HOST}/{repo}" for repo in REPOS]
IP = r"([0-9a-fA-F:.]+)"
TIME = re.compile(r"^(\d\d:\d\d:\d\d\.\d{1,9})\s+http\.c:\d+\s+(.*)$")
TARGET = re.escape(HOST)
FAILURE = re.compile(
    rf"(Failed to connect to {TARGET} port 443 (?:after \d+ ms: )?"
    r"(?:Could not connect to server|Connection timed out|Connection refused|Network is unreachable)"
    rf"|Could not resolve host: {TARGET})", re.I)


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def public_ip(version):
    """Observe egress at an independent service. The route to PTB may differ."""
    endpoint = "api.ipify.org" if version == 4 else "api6.ipify.org"
    try:
        data = subprocess.check_output(
            ["curl", "--disable", f"-{version}", "--fail", "--silent", "--max-time", "4",
             "--max-filesize", "64", f"https://{endpoint}"], timeout=6)
        ip = ipaddress.ip_address(data.decode("ascii").strip())
        if ip.version == version and ip.is_global and "%" not in str(ip):
            return str(ip)
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return None


def context():
    env = os.environ
    info = {k: env.get(k) for k in (
        "GITHUB_REPOSITORY", "GITHUB_WORKFLOW", "GITHUB_RUN_ID", "GITHUB_RUN_ATTEMPT",
        "GITHUB_JOB", "GITHUB_SHA", "RUNNER_NAME", "RUNNER_OS", "RUNNER_ARCH", "ImageVersion")}
    info.update(utc=now(), host=HOST, port=443, repositories=URLS, resolved_ips=[])
    try:
        answers = socket.getaddrinfo(HOST, 443, type=socket.SOCK_STREAM)
        info["resolved_ips"] = sorted({str(ipaddress.ip_address(a[4][0])) for a in answers})
    except socket.gaierror as error:
        info["resolver_error"] = error.errno
    if env.get("GITHUB_ACTIONS") == "true" and env.get("PTB_RUNNER_ENV") == "github-hosted":
        versions = {ipaddress.ip_address(ip).version for ip in info["resolved_ips"]} or {4}
        info["egress_at_ipify"] = {f"IPv{v}": public_ip(v) for v in sorted(versions)}
    return info


def transport(line, resolved):
    # Git traces from --jobs 3 interleave. Attribute bare IPs only if DNS agrees.
    # Never copy arbitrary trace lines, headers, query strings or response bodies.
    match = TIME.match(line)
    if not match:
        return None
    clock, payload = match.groups()
    if payload.startswith("=> Send header: "):
        for repo in REPOS:
            for method, operation in (("GET", "info/refs"), ("POST", "git-upload-pack")):
                target = f"{method} /{repo}/{operation}"
                if payload.startswith(("=> Send header: " + target + "?", "=> Send header: " + target + " ")):
                    return clock, {"event": "request", "target": target}
    if not payload.startswith("== Info: "):
        return None
    message = payload.removeprefix("== Info: ")
    if FAILURE.fullmatch(message):
        return clock, {"event": "error", "message": message}
    for event, pattern in (
        ("trying", rf"\s*Trying \[?{IP}\]?:443\.\.\."),
        ("connected", rf"Connected to {TARGET} \({IP}\) port 443\b.*"),
        ("connected", rf"Established connection to {TARGET} \(\[?{IP}\]? port 443\).*"),
        ("connect_failed", rf"connect to \[?{IP}\]? port 443 .*failed: .*"),
    ):
        m = re.fullmatch(pattern, message, re.I)
        if not m:
            continue
        try:
            ip = str(ipaddress.ip_address(m[1]))
        except ValueError:
            continue
        if event == "connected" or ip in resolved:
            detail = {"event": event, "address": ip, "port": 443}
            if event == "connect_failed":
                reason = message.partition("failed: ")[2]
                if reason in ("Connection refused", "Connection timed out", "Network is unreachable",
                              "No route to host", "Immediate connect fail"):
                    detail["reason"] = reason
            return clock, detail
    return None


def collect(folder, info):
    events = []
    for trace in sorted(folder.glob("*.trace")):
        started = datetime.fromisoformat(trace.with_suffix(".utc").read_text().strip().replace("Z", "+00:00"))
        with trace.open(encoding="utf-8", errors="replace") as stream:
            for line in stream:
                item = transport(line.rstrip(), info["resolved_ips"])
                if item:
                    clock, detail = item
                    day = started.date() + timedelta(days=clock[:8] < started.strftime("%H:%M:%S"))
                    events.append(dict(utc=f"{day}T{clock}Z", batch=trace.stem, **detail))
    return events


def git_errors(lines):
    # The Git error identifies the repository even when parallel curl traces do not.
    for line in lines:
        for url in URLS:
            for path in (url, url + "/"):
                prefix = f"fatal: unable to access '{path}': "
                if line.startswith(prefix) and FAILURE.fullmatch(line[len(prefix):].strip()):
                    yield line.strip()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=["start", "errors", "finish"])
    args = parser.parse_args()
    folder = Path(os.environ["RUNNER_TEMP"]) / "ptb-diagnostics"
    output = folder / "ptb-connectivity.json"
    if args.phase == "errors":
        # Timestamp the original Git diagnostics on arrival. Parallel Git may buffer stderr.
        with (folder / "errors.jsonl").open("a", encoding="utf-8") as errors:
            for error in git_errors(sys.stdin):
                print(json.dumps({"logged_utc": now(), "message": error}), file=errors, flush=True)
        return
    if args.phase == "start":
        folder.mkdir(mode=0o700, exist_ok=True)
        info = context()
    elif output.is_file():
        info = json.loads(output.read_text(encoding="utf-8"))
        info["end_utc"] = now()
        info["transport"] = collect(folder, info)
        errors = folder / "errors.jsonl"
        info["git_errors"] = [json.loads(line) for line in errors.read_text().splitlines()] if errors.exists() else []
    else:
        print("No PTB connection metadata available.")
        return
    data = json.dumps(info, indent=2)
    output.write_text(data + "\n", encoding="utf-8")
    print(data)
    if args.phase == "finish":
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
            print("### PTB GitLab connectivity (UTC)\n", file=summary)
            print("See **Set up job** for the runner cloud and region. "
                  "Egress at ipify can differ from the source address seen by PTB.\n", file=summary)
            print("~~~json\n" + data + "\n~~~", file=summary)


if __name__ == "__main__":
    main()
