"""Spark's offline launcher. Use 'python spark.py --help' from the extracted release."""
import argparse
from contextlib import closing
import hashlib
import os
from pathlib import Path
import re
import subprocess
import sys


ROOT = Path(__file__).resolve().parent
ENV = ROOT / ".venv"
PYTHON = ENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
MARKER = ENV / ".spark-runtime"
WHEELS = ROOT / "vendor"
LOCK = ROOT / "hive" / "requirements.txt"


def arguments():
    parser = argparse.ArgumentParser(description="Spark private installation and recovery")
    actions = parser.add_subparsers(dest="action", required=True, metavar="command")
    setup = actions.add_parser("setup", help="prepare offline dependencies and initialize a new local database")
    setup.add_argument("--runtime-only", action="store_true", help="install dependencies without touching any data")
    actions.add_parser("doctor", help="check the installation without starting Spark")
    actions.add_parser("start", help="serve in the foreground on 127.0.0.1")
    for action, description in (
        ("backup", "write a new standalone snapshot and .sha256 file"),
        ("verify", "check snapshot, checksum and database integrity"),
        ("rehearse", "restore to a temporary directory, migrate, check and remove it"),
        ("restore", "recover to a new directory, leaving current data untouched"),
    ):
        command = actions.add_parser(action, help=description)
        command.add_argument("snapshot", type=Path, help="path to a snapshot file")
        if action == "restore":
            command.add_argument("directory", type=Path, help="a new, unused directory")
    return parser.parse_args()


def check_wheels():
    pins = {}
    files = set()
    for line in LOCK.read_text(encoding="ascii").splitlines():
        match = re.fullmatch(
            r'([A-Za-z0-9_]+)==([0-9.]+)(; sys_platform == "win32")? --hash=sha256:([a-f0-9]{64})',
            line,
        )
        if not match:
            raise RuntimeError("Unexpected dependency lock format. Re-extract the full release.")
        name, version, windows, expected = match.groups()
        candidates = list(WHEELS.glob(f"{name.lower()}-{version}-*.whl"))
        if len(candidates) != 1 or candidates[0].is_symlink():
            raise RuntimeError(f"Expected one bundled {name} wheel. Re-extract the full release.")
        wheel = candidates[0]
        with wheel.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                raise RuntimeError(f"{name} checksum failed. Replace this release with a trusted copy.")
        files.add(wheel)
        if not windows or sys.platform == "win32":
            pins[name] = version
    if not pins or files != set(WHEELS.glob("*.whl")):
        raise RuntimeError("The vendor directory and dependency lock do not match.")
    return pins


def create_runtime():
    print("Preparing Spark offline from verified local wheels...", flush=True)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PIP_", "PYTHON"))}
    env["PIP_CONFIG_FILE"] = os.devnull
    ENV.mkdir(mode=0o700, exist_ok=False)
    subprocess.run([sys.executable, "-I", "-B", "-m", "venv", ENV], env=env, check=True)
    subprocess.run([
        PYTHON, "-I", "-B", "-m", "pip", "--isolated", "--disable-pip-version-check",
        "--no-cache-dir", "install", "-q", "--no-index", "--only-binary=:all:",
        "--no-deps", "--no-compile", "--require-hashes", "--find-links", WHEELS, "-r", LOCK,
    ], env=env, check=True)
    MARKER.touch(exist_ok=False)


def main():
    args = arguments()
    if sys.version_info < (3, 11):
        raise RuntimeError("Spark needs Python 3.11 or newer with venv and SQLite.")
    if os.name == "posix":
        os.umask(0o077)
    from importlib.metadata import version, PackageNotFoundError
    import sqlite3

    if sqlite3.sqlite_version_info < (3, 31):
        raise RuntimeError("Use a Python build with SQLite 3.31 or newer.")
    try:
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute("SELECT json_valid('{}')")
    except sqlite3.Error:
        raise RuntimeError("Use a Python build with SQLite JSON support.") from None
    pins = check_wheels()
    if args.action == "setup" and not os.path.lexists(ENV):
        create_runtime()
    if ENV.is_symlink() or not (PYTHON.is_file() and MARKER.is_file() and (ENV / "pyvenv.cfg").is_file()):
        if os.path.lexists(ENV):
            raise RuntimeError("Unrecognized or incomplete .venv. Use a fresh release folder and run setup.")
        raise RuntimeError("Run setup first. Use setup --runtime-only for an existing backup.")
    if Path(sys.prefix).resolve() != ENV.resolve() or not sys.flags.isolated:
        if os.environ.get("_SPARK_LAUNCHER_CHILD"):
            raise RuntimeError("The private Python environment did not activate. Use a fresh release folder.")
        env = dict(os.environ, _SPARK_LAUNCHER_CHILD="1")
        return subprocess.call([PYTHON, "-I", "-B", Path(__file__).resolve(), *sys.argv[1:]], env=env)
    for package, expected in pins.items():
        try:
            if version(package) != expected:
                raise RuntimeError(f"Incorrect {package} version. Use setup in a fresh release folder.")
        except PackageNotFoundError:
            raise RuntimeError(f"Missing {package}. Use setup in a fresh release folder.") from None
    print(f"OK   Python {sys.version.split()[0]}, SQLite {sqlite3.sqlite_version}, verified dependency pins.", flush=True)
    if args.action == "setup" and args.runtime_only:
        print("OK   Runtime ready. No Spark database opened.")
        return 0

    sys.path.insert(0, str(ROOT / "hive"))
    from django.core.exceptions import ImproperlyConfigured
    from django.core.management.base import CommandError
    from django.db import DatabaseError
    from hiveapp import operations, recovery
    try:
        operations.run(args)
    except (ImproperlyConfigured, CommandError, DatabaseError, sqlite3.Error, recovery.RecoveryError) as exc:
        raise RuntimeError(str(exc)) from None
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
    except subprocess.CalledProcessError:
        sys.exit("Spark could not prepare its runtime. Check venv, ensurepip and disk space, then use a fresh folder.")
    except (RuntimeError, OSError, ImportError) as error:
        sys.exit(f"Spark could not continue. {error}")
