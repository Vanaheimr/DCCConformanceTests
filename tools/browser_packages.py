"""Build isolated browser consumers for the checkout, npm pack and registry releases."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

RELEASE = Path("runners/npm-release")
DCC = Path("libs/DCC.TS")
FLAGS = ["--ignore-scripts", "--no-audit", "--no-fund"]


def npm(directory, *args):
    command = shutil.which("npm")
    if not command:
        raise RuntimeError("npm is required")
    return subprocess.run([command, *args], cwd=directory, text=True, encoding="utf8",
                          stdout=subprocess.PIPE, check=True, timeout=180).stdout


def package_metadata(directory):
    lock = json.loads((directory / "package-lock.json").read_text(encoding="utf8"))["packages"]
    names = ("@vanaheimr/dcc", "@vanaheimr/cose", "@vanaheimr/metrological-cbor", "dcc-js")
    return {name: {field: lock["node_modules/" + name][field] for field in ("version", "integrity")}
            for name in names if "node_modules/" + name in lock}


def install(directory, mode):
    directory.mkdir()
    if mode == "release":
        for name in ("package.json", "package-lock.json"):
            shutil.copyfile(RELEASE / name, directory / name)
        npm(directory, "ci", *FLAGS)
    else:
        (directory / "package.json").write_text('{"private":true}', encoding="utf8")
        if mode == "packed":
            packed = json.loads(npm(DCC, "pack", "--ignore-scripts", "--json",
                                       "--pack-destination", str(directory)))
            # npm 12 keys the report by package name, earlier npm returns a list.
            [tarball] = packed.values() if isinstance(packed, dict) else packed
            spec = "./" + tarball["filename"]
        else:
            spec = "@vanaheimr/dcc@latest"
        npm(directory, "install", *FLAGS, "--save-exact", spec)
    packages = package_metadata(directory)
    if mode == "packed" and packages["@vanaheimr/dcc"]["integrity"] != tarball["integrity"]:
        raise ValueError("The installed candidate differs from npm pack output")
    return packages


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--latest", action="store_true", help="Also resolve the current npm latest and runtime dependencies")
    args = parser.parse_args()
    for fixture in ("golden", "uncertainty", "generated", "generated-checks"):
        if not Path(f"results/{fixture}.json").is_file():
            suite = fixture.removesuffix("-checks")
            parser.error(f"Run python conformance.py --suite {suite} --export first")
    with TemporaryDirectory(prefix="dcc-browser-") as work:
        source = json.loads((DCC / "package.json").read_text(encoding="utf8"))
        targets = [{"name": "checkout", "root": str(DCC.resolve()), "packages": {
            "@vanaheimr/dcc": {"version": source["version"]}, **package_metadata(DCC)}}]
        for mode in ["packed", "release"] + (["latest"] if args.latest else []):
            root = Path(work) / mode
            print(f"Preparing {mode} consumer", flush=True)
            packages = install(root, mode)
            targets.append(dict(name=mode, root=str(root), packages=packages))
        config = Path(work) / "consumers.json"
        config.write_text(json.dumps(targets), encoding="utf8")
        subprocess.run(["node", "runners/browser-packages.mts", str(config)], check=True)


if __name__ == "__main__":
    main()
