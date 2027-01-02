"""Fresh CA paths and independent decision expectations for XMLDSig and COSE."""
import base64
import hashlib
import json
import os
from pathlib import Path
import subprocess

NET = "runners/net/bin/Release/net11.0/Runner.dll"
RUST = "runners/rust/target/release/dcc-rust-runner" + (".exe" if os.name == "nt" else "")
NODE = "runners/certificate-paths.mjs"
AT = 1798761600  # 2027-01-01 UTC


def run(cmd, data=None):
    raw = subprocess.check_output(cmd, input=json.dumps(data).encode() if data else None)
    return json.loads(raw)


def fingerprint(der):
    return hashlib.sha256(base64.b64decode(der, validate=True)).hexdigest()


def cases(v):
    rows, expected = {}, {}

    def add(name, fmt, wire, status, *, anchors=None, at=AT, leaf="leaf", binding=None):
        rows[name] = {fmt: wire, "anchors": [v["root"]] if anchors is None else anchors, "at": at}
        expected[name] = (status, fingerprint(v[leaf]), binding or ("KeyInfo" if fmt == "xml" else "x5chain"))

    for fmt in ("xml", "cose"):
        for sender, leaf in (("normal", "leaf"), ("rust", "rs"), ("node", "ts"), ("rsa", "rsaLeaf")):
            add(sender + "-" + fmt, fmt, v[sender][fmt], "trusted", leaf=leaf)
        for variant, status in (("included", "trusted"), ("incomplete", "invalid"), ("broken", "invalid"),
                                ("usage", "usage"), ("issuerUsage", "invalid"), ("nonCA", "usage"), ("duplicate", "invalid"),
                                ("reordered", "invalid")):
            add(variant + "-" + fmt, fmt, v[variant][fmt], status)
        wire = v["normal"][fmt]
        for kind, roots, status in (("untrusted", [], "noAnchor"), ("wrong", [v["wrong"]], "invalid"),
                                    ("limited", [v["limited"]], "invalid"),
                                    ("rootUsage", [v["forbidden"]], "invalid"),
                                    ("second", [v["wrong"], v["root"]], "trusted")):
            add(kind + "-" + fmt, fmt, wire, status, anchors=roots)
        add("embedded-root-" + fmt, fmt, v["included"][fmt], "noAnchor", anchors=[])
        add("early-" + fmt, fmt, wire, "time", at=1750000000)
        add("expired-" + fmt, fmt, wire, "time", at=2190000000)
    add("leaf-thumbprint", "cose", v["x5t"], "trusted", binding="x5t")
    add("multiple", "xml", v["multiple"], "trusted")
    add("mixed-signers", "xml", v["mixed"], "trusted")
    changed = v["normal"]["xml"].replace("800.00", "801.00")
    if changed == v["normal"]["xml"]:
        raise ValueError("Missing source measurement")
    add("changed-xml", "xml", changed, None)
    changed = bytearray(base64.b64decode(v["normal"]["cose"]))
    changed[-1] ^= 1
    add("changed-cose", "cose", base64.b64encode(changed).decode(), None)
    return rows, expected


def check(v, rows, expected, results):
    if set(results) != {"dotnet", "rust", "ts", "wasm"}:
        raise ValueError(f"Unexpected readers: {sorted(results)}")
    for engine, output in results.items():
        if output.keys() != rows.keys():
            raise ValueError(f"{engine} missing cases")
        for name, (status, leaf, binding) in expected.items():
            r = output[name]
            valid = status is not None
            trusted = status == "trusted" and name != "mixed-signers"
            signers = r["signers"]
            path = signers[0].get("path") if signers else None
            ok = r["integrity"] is valid and r["authenticated"] is trusted
            ok &= len(signers) == (2 if name in ("multiple", "mixed-signers") else 1)
            ok &= all(s["valid"] is valid for s in signers)
            if valid:
                ok &= all(s["algorithm"] for s in signers)
            if not valid:
                ok &= path is None
            if name == "multiple":
                second = signers[1]["path"]
                ok &= second["status"] == "trusted" and second["certificates"][0]["fingerprint"] == fingerprint(v["rsaLeaf"])
            if name == "mixed-signers":
                ok &= signers[1]["path"]["status"] == "missing"
            if valid:
                ok &= bool(path and path["status"] == status and path["binding"] == binding and
                           path["at"] == rows[name]["at"] and path["revocation"] == path["timestamp"] == "notChecked")
                if status != "trusted":
                    ok &= bool(path and not path.get("anchor"))
                else:
                    ok &= bool(path and path.get("anchor") == fingerprint(v["root"]) and
                               [c["fingerprint"] for c in path["certificates"]] ==
                               [leaf, fingerprint(v["issuer"])] + ([fingerprint(v["root"])] if name.startswith("included-") else []))
                    if path:
                        for index, cert in enumerate(path["certificates"]):
                            ok &= cert["ca"] is (index > 0) and bool(cert["subject"] and cert["issuer"])
                            ok &= cert["notBefore"] <= rows[name]["at"] <= cert["notAfter"]
            if not ok:
                raise ValueError(f"{engine}/{name} expected {status}: {r}")


def main():
    v = run(["node", NODE, "issue", RUST, NET])
    rows, expected = cases(v)
    results = {"dotnet": run(["dotnet", NET, "--paths"], rows), "rust": run([RUST, "--paths"], rows),
               **run(["node", NODE, "verify"], rows)}
    check(v, rows, expected, results)
    out = Path("results/certificate-paths.json")
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({"cases": rows, "expected": expected}), encoding="utf-8")
    print(f"Certificate paths: {len(rows)} cases x {len(results)} readers passed")


if __name__ == "__main__":
    main()
