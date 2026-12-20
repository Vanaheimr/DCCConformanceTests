"""Install the test dependencies and build each implementation in its own project."""
import shutil
import subprocess
import sys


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
                    "runners/signatures.mts", "runners/node.mjs", "runners/dcc-signatures.mjs",
                    "runners/dcc-signatures-cli.mjs", "runners/cose-ts-cli.mjs",
                    "runners/dcc-browser.mjs", "runners/browser.mjs"], check=True)
    subprocess.run(["dotnet", "build", "-c", "Release", "runners/net"], check=True)


if __name__ == "__main__":
    main()
