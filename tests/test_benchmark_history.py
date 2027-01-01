"""Historical comparisons and the trust boundary for GitHub Actions artifacts."""
import contextlib
import io
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
import zipfile
from unittest.mock import patch

from tools import benchmark_artifacts as artifacts, benchmark_history as history, crypto_benchmarks as crypto


def snapshot(day, value, context="same"):
    group = dict(environment=dict(utc=f"2027-01-{day:02d}T12:00:00+00:00"),
                 points={"DCC.RS / voltage / xml-xml / medianNs": [context, value]})
    return dict(version=1, scope="ci", platform="ubuntu", run=str(day), groups=dict(native=group))


def browser(version="1", batch=2, digest="same"):
    env = dict(system="Windows-11", machine="AMD64", logicalCpus=8, node="v26.1", dotnetSdk="11.0", rustc="rustc 1.98")
    rows = [dict(peer=peer, engine="firefox", browserVersion=version, batch=batch, case="voltage", operation="xml-xml",
                 medianNs=1000000, p95Ns=1000000, samplesNs=[1000000], endRssBytes=200, inputSha256=digest,
                 outputSha256="target") for peer in ("DCC.TS", "DCC.RS")]
    return dict(version=1, environment=env, cases=["voltage"], operations=["xml-xml"], engines=["firefox"],
                samples=1, warmup=1, rows=rows)


class RegressionTests(unittest.TestCase):
    def test_require_relative_absolute_and_noise_margins(self):
        def status(now, prior=(1, 1, 1), metric="medianNs", unit=1e6):
            return history.evaluate(metric, now * unit, [v * unit for v in prior])["status"]

        self.assertEqual(status(2, (1, 1)), "collecting")
        self.assertEqual(status(1.25), "stable")
        self.assertEqual(status(1.26), "regression")
        self.assertEqual(status(.5), "improvement")
        self.assertEqual(status(.1, (.01, .01, .01)), "stable")
        self.assertEqual(status(1.6, (.8, 1, 1.2)), "stable")
        self.assertEqual(status(1.6, (1, 1, 1, 100)), "regression")
        self.assertEqual(status(8, metric="peakRssBytes", unit=2**20), "stable")
        self.assertEqual(status(10, metric="endRssBytes", unit=2**20), "regression")

    def test_newest_matching_runs_only_no_self_comparison(self):
        prior = [snapshot(i, 1000000) for i in range(1, 13)]
        prior.extend([prior[1], snapshot(13, 1, "other"), snapshot(14, 1) | dict(scope="nightly"),
                      snapshot(15, 1) | dict(platform="windows"), snapshot(16, 1), snapshot(17, 1)])
        report = history.history(snapshot(16, 1700000), reversed(prior), [])
        row, = report["rows"]
        self.assertEqual(row["status"], "regression")
        self.assertEqual([p["run"] for p in row["history"]], list(map(str, range(3, 13))))
        self.assertEqual(row["changePercent"], 70)
        self.assertIn("+70.0%", history.markdown(report))
        self.assertEqual(report["counts"], dict(regression=1))

    def test_incomplete_history_is_visible(self):
        report = history.history(snapshot(5, 2000000), [snapshot(1, 1), snapshot(1, 1), snapshot(2, 1),
                                                       snapshot(3, float("nan")), {}], [])
        self.assertEqual(report["counts"], dict(collecting=1))
        self.assertEqual(len(report["warnings"]), 2)
        self.assertIn("collecting", history.markdown(report))

    def test_context_is_independent_of_revisions_but_sensitive_to_measurement_changes(self):
        def points(report):
            return history.series("browser", report)["points"]

        report = browser()
        before = points(report)
        report["environment"]["suite"] = "new-commit"
        self.assertEqual(before, points(report))
        for changed in [browser("2"), browser(batch=4), browser(digest="other"), browser() | dict(warmup=2)]:
            self.assertNotEqual(before, points(changed))
        report["rows"][0]["medianNs"] = 1
        with self.assertRaises(ValueError):
            points(report)


    def test_signature_series_separate_providers_and_require_proof_counts(self):
        timing = dict(samplesNs=[123], medianNs=123)
        stages = dict.fromkeys(crypto.STAGES, timing)
        rows = [dict(peer=peer, runner=peer, profile="ed25519", stages=stages, peakRssBytes=200)
                for peer in crypto.PEERS]
        report = dict(version=1, environment=browser()["environment"], profiles=["ed25519"],
                      rows=rows, inputSha256="xml", payloadSha256="cbor", warmup=1, samples=1, crossChecks=12)
        points = history.series("crypto", report)["points"]
        self.assertEqual(len(points), 24)
        rows[1]["runner"] = "DCC.NET-Portable"
        portable = history.series("crypto", report)["points"]
        self.assertEqual(len(points.keys() - portable.keys()), 8)
        self.assertIn("DCC.NET-Portable / ed25519 / xmlVerify / medianNs", portable)
        with self.assertRaises(ValueError):
            history.series("crypto", report | dict(crossChecks=11))

    def test_strict_cli_local_replay_and_report_escaping(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.chdir(tmp), contextlib.redirect_stdout(io.StringIO()):
            path = Path("results/browser-benchmarks.json")
            path.parent.mkdir()
            report = browser()
            report["environment"]["suite"] = "</script><script>unexpected()</script>"
            with patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": ""}), patch("sys.argv", ["history", "--kind", "browser"]):
                for day in (1, 2, 3, 3):
                    report["environment"]["utc"] = f"2027-01-0{day}T12:00:00+00:00"
                    path.write_text(json.dumps(report))
                    history.main()
            self.assertEqual(len(list(Path("results/benchmark-archive").glob("*.json"))), 3)
            report["environment"]["utc"] = "2027-01-04T12:00:00+00:00"
            report["rows"][0].update(samplesNs=[2000000], medianNs=2000000, p95Ns=2000000)
            path.write_text(json.dumps(report))
            args = ["history", "--kind", "browser", "--strict", "--no-archive"]
            with patch("sys.argv", args), patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": ""}), self.assertRaises(SystemExit) as exc:
                history.main()
            self.assertEqual(exc.exception.code, 1)
            self.assertEqual(len(list(Path("results/benchmark-archive").glob("*.json"))), 3)
            summary = json.loads(Path("results/benchmark-history.json").read_bytes())
            self.assertEqual(summary["counts"], dict(regression=1, stable=3))
            page = Path("results/benchmark-history.html").read_text(encoding="utf-8")
            self.assertNotIn("<script>unexpected()", page)
            self.assertIn("DCC.TS / voltage", page)


def archive(files):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as data:
        for name, value in files.items():
            data.writestr(name, json.dumps(value))
    return stream.getvalue()


@patch.dict(os.environ, GITHUB_RUN_ID="9")
class ArtifactTests(unittest.TestCase):
    def test_select_successful_master_runs_and_validate_provenance(self):
        runs = [dict(id=i, head_branch="master", event="push", conclusion="success",
                     run_attempt=1, head_sha="sha") for i in range(1, 11)]
        runs[0]["event"] = "pull_request"
        runs[1]["conclusion"] = "failure"
        runs[2]["head_branch"] = "feature"
        runs[3]["run_attempt"] = 2
        runs[4]["head_sha"] = "different"
        files = [dict(id=i, name="performance-ci-ubuntu", workflow_run=dict(id=i),
                      size_in_bytes=1000, expired=i == 6) for i in range(1, 11)]
        files[6]["name"] = "performance-nightly-ubuntu"
        downloads = []

        def api(path):
            if path.startswith("workflows/ci.yml/"):
                return json.dumps(dict(workflow_runs=runs))
            if path.startswith("artifacts?name=performance-ci-ubuntu"):
                return json.dumps(dict(artifacts=files))
            run = int(path.split("/")[1])
            downloads.append(run)
            return archive({artifacts.SNAPSHOT: snapshot(run, 10000) | dict(attempt="1", sha="sha")})

        warnings = []
        with patch.object(artifacts, "api", api):
            item, = artifacts.previous("ci", "ubuntu", 10, warnings)
        self.assertEqual(item["run"], "8")
        self.assertEqual(downloads, [8, 5, 4])
        self.assertEqual(len(warnings), 2)

    def test_missing_service_and_unexpected_archive(self):
        warnings = []
        with patch.object(artifacts, "api", side_effect=subprocess.TimeoutExpired("gh", 45)):
            self.assertFalse(list(artifacts.previous("ci", "ubuntu", 10, warnings)))
        self.assertTrue(warnings)
        with self.assertRaises(ValueError):
            artifacts.unpack(archive({artifacts.SNAPSHOT: {}, "../file": {}}))
