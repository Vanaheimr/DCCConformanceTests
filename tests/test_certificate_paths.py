"""Check the path oracle independently of any certificate library."""
from copy import deepcopy
import unittest

from tools.certificate_paths import AT, check, fingerprint


class CertificatePathOracle(unittest.TestCase):
    def setUp(self):
        self.der = {"root": "AQ==", "issuer": "Ag==", "leaf": "Aw=="}
        self.rows = {"normal-xml": {"at": AT}}
        self.expected = {"normal-xml": ("trusted", fingerprint(self.der["leaf"]), "KeyInfo")}
        certs = [{"subject": name, "issuer": issuer, "ca": name != "leaf",
                  "notBefore": AT - 1, "notAfter": AT + 1, "fingerprint": fingerprint(self.der[name])}
                 for name, issuer in (("leaf", "issuer"), ("issuer", "root"))]
        path = {"status": "trusted", "binding": "KeyInfo", "at": AT, "certificates": certs,
                "anchor": fingerprint(self.der["root"]), "revocation": "notChecked", "timestamp": "notChecked"}
        signer = {"valid": True, "algorithm": "p256", "path": path}
        report = {"integrity": True, "authenticated": True, "signers": [signer]}
        self.output = {engine: {"normal-xml": deepcopy(report)} for engine in ("dotnet", "ts", "rust", "wasm")}

    def test_require_every_reader(self):
        check(self.der, self.rows, self.expected, self.output)
        del self.output["wasm"]
        with self.assertRaisesRegex(ValueError, "Unexpected readers"):
            check(self.der, self.rows, self.expected, self.output)

    def test_consensus_cannot_replace_the_expected_anchor(self):
        check(self.der, self.rows, self.expected, self.output)
        for reader in self.output.values():
            reader["normal-xml"]["signers"][0]["path"]["anchor"] = fingerprint(self.der["issuer"])
        with self.assertRaisesRegex(ValueError, "normal-xml"):
            check(self.der, self.rows, self.expected, self.output)

    def test_reject_inconsistent_path_metadata(self):
        check(self.der, self.rows, self.expected, self.output)
        for field, value in (("timestamp", "valid"), ("binding", "x5t"), ("at", AT + 1)):
            with self.subTest(field=field):
                output = deepcopy(self.output)
                output["rust"]["normal-xml"]["signers"][0]["path"][field] = value
                with self.assertRaisesRegex(ValueError, "rust/normal-xml"):
                    check(self.der, self.rows, self.expected, output)
