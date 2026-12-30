"""Run Spark's repeatable checks in temporary storage. No account or model required."""
from pathlib import Path
import argparse
import os
import shutil
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
PYTHON = ROOT / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
HIVE = ROOT / "hive"


def clean_environment():
    allow = {"PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "COMSPEC", "TEMP", "TMP", "TMPDIR",
             "HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "PROGRAMFILES", "PROGRAMFILES(X86)",
             "ALLUSERSPROFILE", "PROGRAMDATA", "LANG", "LC_ALL", "LC_CTYPE", "OS", "NUMBER_OF_PROCESSORS"}
    return {name: value for name, value in os.environ.items() if name.upper() in allow}


def run(label, *cmd, cwd=ROOT):
    print(f"\n== {label} ==", flush=True)
    subprocess.run(cmd, check=True, cwd=cwd, env=clean_environment())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--python-only", action="store_true", help="explicitly skip JavaScript checks")
    args = parser.parse_args()
    if not PYTHON.is_file() or not (ROOT / ".venv/.spark-runtime").is_file():
        parser.error("Prepare the local environment first with python -I -B spark.py setup --runtime-only")
    node = shutil.which("node")
    if not args.python_only and not node:
        parser.error("Use Node.js 22+ or pass --python-only to skip JavaScript.")
    for label, suite in [("Standalone client and packaging", "tests"), ("Research lab", "laboratory")]:
        run(label, PYTHON, "-I", "-B", "-S", "-X", "utf8", "-m", "unittest", "discover", "-s", suite)
    manage = (PYTHON, "-E", "-s", "-B", "-X", "utf8", "manage.py")
    run("Schema", *manage, "makemigrations", "--check", "--dry-run", "--settings=hiveapp.testing", cwd=HIVE)
    run("Workspace", *manage, "test", "hiveapp", "--noinput", "--settings=hiveapp.testing", cwd=HIVE)
    if not args.python_only:
        modules = sorted((ROOT / "nectar/tests").glob("*.test.mjs"))
        if not modules:
            raise RuntimeError("No JavaScript tests found.")
        run("Browser models", node, "--test", *modules)
    print("OK   Python checks passed." if args.python_only else "OK   Python and JavaScript checks passed.")
    if args.python_only:
        print("SKIP JavaScript checks were omitted by request.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, subprocess.CalledProcessError) as err:
        sys.exit(f"Checks stopped. {err}")
