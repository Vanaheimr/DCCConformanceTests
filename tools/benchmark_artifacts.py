"""Load only benchmark snapshots from successful master builds of the same workflow."""
import io
import json
import os
import subprocess
import zipfile
import zlib

SNAPSHOT = "benchmark-snapshot.json"
MAX_BYTES = 4 * 1024 * 1024


def api(endpoint):
    repo = os.environ["GITHUB_REPOSITORY"]
    return subprocess.check_output(["gh", "api", f"repos/{repo}/actions/{endpoint}"], timeout=45)


def unpack(data):
    # No extraction to disk and no code from previous builds.
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        if archive.namelist() != [SNAPSHOT] or archive.getinfo(SNAPSHOT).file_size > MAX_BYTES:
            raise ValueError("Unexpected benchmark archive")
        return json.loads(archive.read(SNAPSHOT))


def previous(scope, platform, limit, warnings):
    name = f"performance-{scope}-{platform}"
    current = int(os.environ["GITHUB_RUN_ID"])
    try:
        runs = json.loads(api(f"workflows/{scope}.yml/runs?branch=master&status=success&per_page=100"))
        allowed = {r["id"]: r for r in runs["workflow_runs"]
                   if r["id"] < current and r["head_branch"] == "master" and r["conclusion"] == "success"
                   and r["event"] in ("push", "schedule", "workflow_dispatch")}
        artifacts = json.loads(api(f"artifacts?name={name}&per_page=100"))["artifacts"]
    except (OSError, subprocess.SubprocessError, KeyError, ValueError):
        warnings.append("GitHub benchmark history could not be listed")
        return
    seen = set()
    for item in sorted(artifacts, key=lambda a: a["id"], reverse=True):
        run = (item.get("workflow_run") or {}).get("id")
        if run not in allowed or run in seen or item["expired"] or item["name"] != name:
            continue
        seen.add(run)
        try:
            if item["size_in_bytes"] > MAX_BYTES:
                raise ValueError("Oversized history")
            snapshot = unpack(api(f"artifacts/{int(item['id'])}/zip"))
            if (snapshot["run"] != str(run) or snapshot["attempt"] != str(allowed[run]["run_attempt"])
                    or snapshot["sha"] != allowed[run]["head_sha"]):
                raise ValueError("Snapshot provenance mismatch")
            yield snapshot
        except (OSError, subprocess.SubprocessError, KeyError, ValueError, TypeError, zipfile.BadZipFile, zlib.error, RuntimeError):
            warnings.append(f"Could not use benchmark snapshot from run {run}")
        if len(seen) >= limit:
            break
