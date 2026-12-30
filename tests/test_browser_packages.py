"""Installation and isolation checks that do not need an npm connection."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tools.browser_packages import install, package_metadata, RELEASE


class BrowserConsumers(unittest.TestCase):
    def test_published_inputs_are_pinned_to_registry_artifacts(self):
        manifest = json.loads((RELEASE / "package.json").read_text(encoding="utf8"))
        lock = json.loads((RELEASE / "package-lock.json").read_text(encoding="utf8"))
        self.assertEqual(lock["packages"][""]["dependencies"], manifest["dependencies"])
        self.assertEqual(set(package_metadata(RELEASE)), {
            "@vanaheimr/dcc", "@vanaheimr/cose", "@vanaheimr/metrological-cbor", "dcc-js",
        })
        for name, row in lock["packages"].items():
            if name:
                self.assertTrue(row["resolved"].startswith("https://registry.npmjs.org/"))
                self.assertTrue(row["integrity"].startswith("sha512-"))
        with TemporaryDirectory() as work, patch("tools.browser_packages.npm") as npm:
            root = Path(work) / "release"
            self.assertEqual(install(root, "release"), package_metadata(RELEASE))
            self.assertEqual(npm.call_args.args[:2], (root, "ci"))
            self.assertIn("--ignore-scripts", npm.call_args.args)

    def test_candidate_uses_the_tarball_and_checks_its_integrity(self):
        package = {"filename": "dcc.tgz", "integrity": "sha512-test"}

        def fake_npm(directory, command, *args):
            self.assertIn("--ignore-scripts", args)
            if command == "pack":
                return json.dumps(report)
            self.assertEqual(command, "install")
            self.assertIn("./dcc.tgz", args)
            entry = {"version": "0.5.0", "integrity": integrity}
            lock = {"packages": {"node_modules/@vanaheimr/dcc": entry}}
            (directory / "package-lock.json").write_text(json.dumps(lock), encoding="utf8")

        for report in ([package], {"@vanaheimr/dcc": package}):
            with TemporaryDirectory() as work, patch("tools.browser_packages.npm", fake_npm):
                integrity = package["integrity"]
                install(Path(work) / "packed", "packed")
                integrity = "sha512-unexpected"
                with self.assertRaises(ValueError):
                    install(Path(work) / "bad", "packed")
