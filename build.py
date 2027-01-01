"""Install the test dependencies and build each implementation in its own project."""
import shutil
import subprocess
import sys
from pathlib import Path


def build_runner():
    # Restore evaluates COSE's package fallback before ProjectReference metadata
    # is applied. Give every project the same source path from the start.
    project = Path("libs/MetrologicalCBOR.NET/MetrologicalCBOR/MetrologicalCBOR.csproj").resolve(strict=True)
    subprocess.run(["dotnet", "build", "-c", "Release", "runners/net",
                    f"-p:MetrologicalCBORProject={project}"], check=True)


def main():
    npm = shutil.which("npm")
    if not npm:
        sys.exit("Install Node.js with npm first.")
    subprocess.run([sys.executable, "-m", "pip", "install", "-r", "requirements.txt"], check=True)
    for project in ("libs/DCC.TS", "libs/dcc-js", "runners"):
        subprocess.run([npm, "ci", "--ignore-scripts", "--no-audit"], cwd=project, check=True)
        if project != "runners":
            subprocess.run([npm, "run", "build"], cwd=project, check=True)
    subprocess.run(["node", "libs/DCC.TS/node_modules/typescript/bin/tsc", "--ignoreConfig",
                    "--noEmit", "--allowImportingTsExtensions", "--allowJs", "--checkJs", "--strict",
                    "--skipLibCheck", "--target", "es2024", "--module", "nodenext",
                    "--typeRoots", "libs/DCC.TS/node_modules/@types", "--types", "node",
                    "runners/signatures.mts", "runners/benchmark.mjs", "runners/crypto-benchmark.mjs",
                    "runners/browser-benchmark.mjs", "runners/node.mjs", "runners/dcc-signatures.mjs",
                    "runners/dcc-signatures-cli.mjs", "runners/cose-ts-cli.mjs",
                    "runners/dcc-browser.mjs", "runners/browser.mjs", "runners/browser-packages.mts"], check=True)
    build_runner()
    subprocess.run(["cargo", "build", "--release", "--locked", "--manifest-path", "runners/rust/Cargo.toml",
                    "--target-dir", "runners/rust/target"], check=True)
    subprocess.run(["node", "libs/DCC.RS/scripts/build-wasm.mjs", "--install"], check=True)
    # The worker imports the generated Wasm declarations as browser ESM.
    subprocess.run(["node", "libs/DCC.TS/node_modules/typescript/bin/tsc", "--ignoreConfig",
                    "--noEmit", "--allowImportingTsExtensions", "--allowJs", "--checkJs", "--strict",
                    "--skipLibCheck", "--target", "es2024", "--module", "esnext", "--moduleResolution", "bundler",
                    "--typeRoots", "libs/DCC.TS/node_modules/@types", "--types", "node",
                    "runners/browser-crypto-worker.mts", "runners/browser-crypto.mjs"], check=True)


if __name__ == "__main__":
    main()
