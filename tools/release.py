"""Build a reproducible Spark ZIP from one reviewed local Git commit. Never publishes."""
import argparse
import hashlib
import io
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import zipfile


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from verify_release import require_components

INVENTORY = "SHA256SUMS"
PACKAGE = "Spark"
FILES = {
    ".gitignore", ".gitattributes", "README.md", "CONTRIBUTING.md", "SECURITY.md",
    "CHANGELOG.md", "NOTICE.md", "LICENSE", "LICENSE.md", "spark.py", "spark.sh",
    "spark.cmd", "spark_client.py", "verify_release.py", INVENTORY, "hive/manage.py",
    "hive/serve.py", "hive/requirements.txt",
    "tools/tour.css",
    "examples/first-idea.html", "examples/review_queue.py", "examples/README.md",
}
# Expand deliberately when the source layout changes. Never walk the installation.
PATTERNS = (
    r"hive/hiveapp/(?:structured_graph/|migrations/|management/(?:commands/)?)?[\w-]+\.py",
    r"hive/hiveapp/assets/[\w-]+\.(?:css|js)",
    r"hive/hiveapp/templates/[\w-]+\.html",
    r"nectar/dist/(?:views/[\w-]+\.js|styles/[\w-]+\.css)",
    r"nectar/tests/[\w.-]+\.mjs",
    r"vendor/[\w.-]+\.whl",
    r"docs/[\w.-]+\.(?:md|schema\.json|svg|png)",
    r"(?:tools|tests)/[\w.-]+\.(?:py|mjs)",
    r"laboratory/(?:[\w-]+/){0,2}[\w.-]+\.(?:py|md|json|txt|csv)",
    r"\.github/(?:ISSUE_TEMPLATE/)?[\w-]+\.md",
)
ALLOW = re.compile("|".join(PATTERNS), re.ASCII)
SUSPECT = re.compile(
    rb"(?i)(?:[A-Z]:[\\/]users[\\/]|/(?:home|users)/[A-Za-z0-9._-]+/"
    rb"|-----BEGIN [A-Z0-9 -]{0,40}PRIVATE KEY-----"
    rb"|(?:sk-(?:proj-)?|github_pat_|ghp_)[A-Za-z0-9_-]{20,}"
    rb"|https?://[^/\s:]+:[^/\s]+@|[\x00])"
)


def git(*args):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env["GIT_TERMINAL_PROMPT"] = "0"
    return subprocess.check_output(
        ["git", "-c", "core.fsmonitor=false", "--no-replace-objects", "--no-pager", *args],
        cwd=ROOT, env=env,
    )


def allowed(name):
    parts = PurePosixPath(name).parts
    return (re.fullmatch(r"[a-zA-Z0-9_./-]+", name)
            and all(part != ".." and not part.endswith((".", " ")) and
                    not re.fullmatch(r"(?i:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])", part.split(".")[0])
                    for part in parts)
            and name == PurePosixPath(name).as_posix()
            and (name in FILES or ALLOW.fullmatch(name)))


def inspect(name, data):
    if not allowed(name):
        raise ValueError(f"Unapproved path {name!r}. Check the staging area before extending the list.")
    if name.endswith((".whl", ".png")):
        return
    # Only these literal rejection fixtures are allowed in the named transport and export tests.
    sample = data
    if name == "hive/hiveapp/test_exchange.py":
        sample = sample.replace(b'"https://' + b'user:fixture@example.invalid"', b'""', 1)
        sample = sample.replace(b'"-----BEGIN ' + b'PRIVATE KEY-----",', b'"",', 1)
    if name == "hive/hiveapp/test_agent_transport.py":
        sample = sample.replace(b'"http://' + b'a:b@127.0.0.1/v1"', b'""', 1)
    if name == "tests/test_spark_client.py":
        sample = sample.replace(b'"https://' + b'u:p@one.invalid"', b'""', 1)
    if len(data) > 2_000_000 or SUSPECT.search(sample):
        raise ValueError(f"Inspect size, private paths, credentials or binary contents in {name}")
    data.decode("utf-8")
    if b"\r" in data:
        raise ValueError(f"Use LF line endings in {name}")


def snapshot(tree):
    files, seen = {}, set()
    for entry in git("ls-tree", "-rz", tree).split(b"\0"):
        if not entry:
            continue
        meta, raw_name = entry.split(b"\t", 1)
        mode, kind, oid = meta.split()
        name = raw_name.decode("utf-8")
        if (mode not in {b"100644", b"100755"} or kind != b"blob"
                or name.casefold() in seen or not allowed(name)):
            raise ValueError(f"Check file type, name, or duplicate path {name!r}.")
        seen.add(name.casefold())
        files[name] = oid
    # Reading objects in one batch also eliminates any race with edits in the working tree.
    stream = io.BytesIO(subprocess.check_output(
        ["git", "--no-replace-objects", "cat-file", "--batch"], cwd=ROOT,
        env={k: v for k, v in os.environ.items() if not k.startswith("GIT_")},
        input=b"".join(oid + b"\n" for oid in files.values()),
    ))
    for name, oid in files.items():
        found, kind, size = stream.readline().split()
        content = stream.read(int(size))
        if (found, kind) != (oid, b"blob") or len(content) != int(size) or stream.read(1) != b"\n":
            raise ValueError("Unexpected Git object.")
        if name != INVENTORY:
            inspect(name, content)
        files[name] = content
    components(files)
    return files


def components(files):
    require_components({name: hashlib.sha256(data).hexdigest() for name, data in files.items()},
                       files.get("hive/requirements.txt", b"").decode("ascii"))


def inventory(files):
    return "".join(f"{hashlib.sha256(files[name]).hexdigest()}  {name}\n"
                   for name in sorted(files) if name != INVENTORY).encode("ascii")


def build(files, dest):
    components(files)
    if files.get(INVENTORY) != inventory(files):
        raise ValueError("Inventory mismatch.")
    if dest.suffix.lower() != ".zip" or dest.is_relative_to(ROOT):
        raise ValueError("Choose a new .zip outside the source tree.")
    check = dest.with_suffix(".zip.sha256")
    if os.path.lexists(check) or os.path.lexists(dest):
        raise ValueError("Choose a new archive and checksum name. Existing files are preserved.")
    with zipfile.ZipFile(dest, "x") as archive:
        for name in sorted(files):
            member = zipfile.ZipInfo(f"{PACKAGE}/{name}", date_time=(2000, 1, 1, 0, 0, 0))
            member.create_system = 3
            member.external_attr = (0o100755 if name == "spark.sh" else 0o100644) << 16
            # Stored bytes work across Python and compression library versions. Wheels are precompressed.
            archive.writestr(member, files[name])
    with dest.open("rb") as src:
        digest = hashlib.file_digest(src, "sha256").hexdigest()
    with check.open("x", encoding="utf-8", newline="\n") as out:
        out.write(f"{digest}  {dest.name}\n")
    return digest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["inventory", "check", "build"])
    parser.add_argument("destination", type=Path, nargs="?")
    args = parser.parse_args()
    if (args.command == "build") != bool(args.destination):
        parser.error("Provide a destination only for build.")
    if (not (ROOT / ".git").exists() or
            Path(git("rev-parse", "--show-toplevel").decode().strip()).resolve() != ROOT):
        raise ValueError("Run from a Spark Git checkout.")
    index = args.command == "inventory"
    tree = (git("write-tree") if index else git("rev-parse", "--verify", "HEAD")).decode().strip()
    files = snapshot(tree)
    expected = inventory(files)
    if index:
        path = ROOT / INVENTORY
        if path.is_symlink() or path.resolve().parent != ROOT:
            raise ValueError("Unsafe inventory location.")
        if path.exists() and (path.read_bytes() != files.get(INVENTORY, b"")
                              and path.read_bytes() != expected):
            raise ValueError("The working inventory has unstaged edits. Review them before continuing.")
        path.write_bytes(expected)
        print("Updated the inventory of staged files. Inspect, stage SHA256SUMS and commit.")
        return
    if files.get(INVENTORY) != expected:
        raise ValueError("Stale inventory. Stage sources, regenerate the inventory, then stage it and commit.")
    if git("status", "--porcelain", "--untracked-files=normal"):
        raise ValueError("Use a clean checkout for release checks.")
    print(f"OK   {len(files)} tracked files at {tree}")
    if args.destination:
        print(f"SHA256   {build(files, args.destination.resolve())}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(f"Release stopped. {error}")
