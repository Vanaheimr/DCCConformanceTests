"""Offline checks for the GitHub Actions checkout diagnostics."""
import json
from pathlib import Path
import socket
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from tools import ptb_diagnostics as diag


TIMEOUT = "Failed to connect to gitlab1.ptb.de port 443 after 133808 ms: Could not connect to server"
PREFIX = "12:58:41.428112 http.c:1033             == Info: "


class CheckoutDiagnosticsTests(unittest.TestCase):
    def test_trace_filters_parallel_connections_and_handles_midnight(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / "pinned-2.utc").write_text("2026-12-21T23:59:52Z")
            (folder / "pinned-2.trace").write_text("\n".join([
                "23:59:53.008100 http.c:832 == Info:   Trying [2001:db8::1]:443...",
                "23:59:53.108100 http.c:832 == Info:   Trying 192.0.2.1:443...",
                "23:59:53.108101 http.c:832 == Info:   Trying 192.0.2.2:443...",
                "00:02:06.916000 http.c:832 == Info: connect to 192.0.2.1 port 443 from 10.1.1.1 port 1234 failed: Connection timed out",
                "00:02:06.916100 http.c:832 == Info: " + TIMEOUT,
            ]))
            events = diag.collect(folder, {"resolved_ips": ["2001:db8::1", "192.0.2.1"]})
            self.assertEqual([e["event"] for e in events], ["trying", "trying", "connect_failed", "error"])
            self.assertEqual(events[0]["utc"], "2026-12-21T23:59:53.008100Z")
            self.assertEqual(events[-1]["utc"], "2026-12-22T00:02:06.916100Z")
            self.assertEqual(events[-1]["batch"], "pinned-2")
            self.assertEqual(events[-1]["message"], TIMEOUT)
            self.assertEqual(events[2]["reason"], "Connection timed out")
            self.assertNotIn("10.1.1.1", json.dumps(events))

    def test_connection_formats_and_allowlisted_request_paths(self):
        for line in ("Connected to gitlab1.ptb.de (192.0.2.1) port 443 (#0)",
                     "Established connection to gitlab1.ptb.de (2001:db8::1 port 443) from 2001:db8::2 port 52000"):
            _, event = diag.transport(PREFIX + line, [])
            self.assertEqual(event["event"], "connected")
            self.assertNotIn("52000", str(event))
        header = "12:58:41.428112 http.c:1010 => Send header: "
        for repo in diag.REPOS:
            path = f"GET /{repo}/info/refs"
            _, event = diag.transport(header + path + "?service=git-upload-pack&token=secret HTTP/2", [])
            self.assertEqual(event, {"event": "request", "target": path})
        for payload in ("Authorization: Bearer secret", "Cookie: session=secret",
                        "GET /private/info/refs HTTP/2", "X-Test: == Info: " + TIMEOUT):
            self.assertIsNone(diag.transport(header + payload, []))
        self.assertIsNone(diag.transport(PREFIX + "Connected to github.com (192.0.2.1) port 443", []))

    def test_git_errors_include_only_public_ptb_paths_and_known_network_errors(self):
        errors = [f"fatal: unable to access '{url}/': {TIMEOUT}" for url in diag.URLS]
        lines = [*errors, errors[0] + " private", errors[1].replace("https://", "https://token@"),
                 errors[2].replace("gitlab1.ptb.de", "example.com"), "Authorization: secret"]
        self.assertEqual(list(diag.git_errors(lines)), errors)

    @patch("tools.ptb_diagnostics.socket.getaddrinfo", side_effect=socket.gaierror(-2, "unresolved"))
    @patch("tools.ptb_diagnostics.subprocess.check_output")
    def test_egress_lookup_is_hosted_only_and_best_effort(self, curl, _dns):
        with patch.dict("os.environ", {}, clear=True):
            self.assertEqual(diag.context()["resolver_error"], -2)
            curl.assert_not_called()
        with patch.dict("os.environ", {"GITHUB_ACTIONS": "true", "PTB_RUNNER_ENV": "github-hosted"}):
            curl.side_effect = subprocess.TimeoutExpired("curl", 6)
            self.assertEqual(diag.context()["egress_at_ipify"], {"IPv4": None})
            curl.side_effect = None
            curl.return_value = b"unexpected response"
            self.assertIsNone(diag.public_ip(4))
            curl.return_value = b"1.1.1.1\n"
            self.assertEqual(diag.public_ip(4), "1.1.1.1")
            self.assertIsNone(diag.public_ip(6))
