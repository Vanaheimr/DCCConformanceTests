"""Install the test dependencies and build each implementation in its own project."""
import shutil
import subprocess
import sys


def main():
    npm = shutil.which("npm")
    if not npm:
        sys.exit("Install Node.js with npm first.")
    subprocess.run([sys.executable, "-m", "pip", "install", "-r", "requirements.txt"], check=True)
    for project in ("libs/DCC.TS", "libs/dcc-js"):
        subprocess.run([npm, "ci", "--ignore-scripts", "--no-audit"], cwd=project, check=True)
        subprocess.run([npm, "run", "build"], cwd=project, check=True)
    subprocess.run(["dotnet", "build", "runners/net"], check=True)


if __name__ == "__main__":
    main()
