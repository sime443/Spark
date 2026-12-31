"""Verify the extracted files against the enclosed inventory. No installation or network."""
import hashlib
import os
from pathlib import Path, PurePosixPath
import re
import sys


REQUIRED = {
    "README.md", "spark.py", "spark.sh", "spark.cmd", "spark_client.py", "verify_release.py",
    "hive/manage.py", "hive/serve.py", "hive/requirements.txt",
    "hive/hiveapp/migrations/0017_workshop.py", "hive/hiveapp/workshop.py",
    "hive/hiveapp/workshop_models.py", "hive/hiveapp/workshop_views.py",
    "hive/hiveapp/recall.py", "hive/hiveapp/recall_local.py", "hive/hiveapp/recall_policy.py",
    "hive/hiveapp/recall_engine.py", "hive/hiveapp/recall_rank.py",
    "hive/hiveapp/templates/board.html", "nectar/dist/views/workspace.js",
    "docs/WORKSHOP.md", "docs/RECALL.md", "docs/PROVIDERS.md", "docs/OPERATIONS.md",
    "tools/check.py", "tools/release.py",
    "tools/tour.py", "tools/tour.mjs", "tools/tour.css", "laboratory/night-market.json",
    "examples/first-idea.html", "examples/review_queue.py", "examples/README.md", "tests/test_review_queue.py",
    "laboratory/README.md", "laboratory/replay.py", "laboratory/questions.csv",
    "laboratory/sources.csv", "laboratory/targets.csv", "laboratory/test_replay.py",
    *("hive/hiveapp/assets/" + name for name in (
        "progress-room.js", "progress-model.js", "live-galaxy.js", "live-galaxy.css",
        "live-sky.js", "live-return.js", "workshop.js", "workshop.css",
    )),
}


def require_components(digests, lock):
    """A freshly regenerated inventory can still describe a partial checkout."""
    missing = REQUIRED.difference(digests)
    if missing:
        raise ValueError(f"Missing release component {min(missing)}")
    wheels = {name for name in digests if name.startswith("vendor/")}
    found = set()
    for row in lock.splitlines():
        pin = re.fullmatch(r'(\w+)==([\d.]+)(?:; sys_platform == "win32")? --hash=sha256:([\da-f]{64})', row)
        if not pin:
            raise ValueError("Check the offline dependency lock format.")
        name, version, digest = pin.groups()
        name = name.lower()
        matches = [p for p in wheels if p.startswith(f"vendor/{name}-{version}-") and p.endswith(".whl")]
        if name in found or len(matches) != 1 or digests[matches[0]] != digest:
            raise ValueError(f"Missing, duplicate or unpinned dependency {name}")
        found.add(name)
        wheels.remove(matches[0])
    if wheels or not {"django", "asgiref", "sqlparse", "waitress", "tzdata"} <= found:
        raise ValueError("Incomplete or unexpected dependency bundle.")


def links(path):
    """Include directory junctions on Windows with Python 3.11."""
    return path.is_symlink() or bool(getattr(path.lstat(), "st_file_attributes", 0) & 0x400)


def extra_files(root, expected):
    for folder, directories, files in os.walk(root, onerror=fail):
        here = Path(folder)
        if here == root and ".git" in directories:
            if links(root / ".git"):
                return True
            directories.remove(".git")
        if any(links(here / name) for name in directories):
            return True
        if any((here / name).relative_to(root).as_posix() not in expected for name in files):
            return True
    return False


def fail(error):
    raise error


def verify(root, fresh=False):
    root = root.resolve()
    inventory = root / "SHA256SUMS"
    if links(inventory):
        raise ValueError("The inventory must be a regular file.")
    expected = {"SHA256SUMS"}
    digests = {}
    seen = {"sha256sums"}
    for row in inventory.read_text(encoding="utf-8").splitlines():
        match = re.fullmatch(r"([0-9a-f]{64})  ([a-zA-Z0-9_./-]+)", row)
        if not match:
            raise ValueError("Invalid inventory line.")
        digest, relative = match.groups()
        key = relative.casefold()
        parts = PurePosixPath(relative).parts
        path = root / relative
        if (not parts or relative.startswith("/") or ".." in parts or ".git" in key.split("/")
                or relative != PurePosixPath(relative).as_posix() or key in seen
                or any(links(root.joinpath(*parts[:n])) for n in range(1, len(parts)+1))
                or not path.resolve().is_relative_to(root) or not path.is_file()):
            raise ValueError(f"Missing, duplicate or unsafe entry {relative}")
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                raise ValueError(f"Contents differ for {relative}")
        expected.add(relative)
        seen.add(key)
        digests[relative] = digest
    lock = "hive/requirements.txt"
    require_components(digests, (root / lock).read_text(encoding="ascii") if lock in digests else "")
    if fresh and extra_files(root, expected):
        raise ValueError("Unexpected files. Run --fresh only in a clean extraction before setup.")
    return len(expected) - 1


if __name__ == "__main__":
    if sys.version_info < (3, 11) or sys.argv[1:] not in ([], ["--fresh"]):
        sys.exit("Use Python 3.11+ and run python -I -B verify_release.py [--fresh]")
    try:
        count = verify(Path(__file__).resolve().parent, "--fresh" in sys.argv)
    except (OSError, ValueError) as error:
        sys.exit("Could not verify release. " + str(error))
    print(f"OK   {count} files match the release inventory.")
