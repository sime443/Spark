"""Package tests run offline against small artificial trees."""
import hashlib
from pathlib import Path
import tempfile
import sys
import unittest
import zipfile


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
import release
import verify_release


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.files = {p: b"fixture\n" for p in verify_release.REQUIRED | {".gitignore", "docs/API.md"}}
        lock = []
        for package in ("django", "waitress", "asgiref", "sqlparse", "tzdata"):
            self.files[f"vendor/{package}-1.0-py3-none-any.whl"] = data = package.encode()
            lock.append(f"{package}==1.0 --hash=sha256:{hashlib.sha256(data).hexdigest()}\n")
        self.files["hive/requirements.txt"] = "".join(lock).encode()
        self.files["SHA256SUMS"] = release.inventory(self.files)

    def test_self_consistent_incomplete_release_fails(self):
        for name in ("hive/hiveapp/workshop.py", "hive/hiveapp/assets/workshop.js", "laboratory/targets.csv",
                     "vendor/waitress-1.0-py3-none-any.whl", "hive/requirements.txt"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                subset = dict(self.files)
                del subset[name]
                subset["SHA256SUMS"] = release.inventory(subset)
                release.build(subset, self.home / "incomplete.zip")
            self.assertFalse((self.home / "incomplete.zip").exists())

    def test_inventory_independent_of_order(self):
        self.assertEqual(self.files["SHA256SUMS"], release.inventory(dict(reversed(self.files.items()))))
        self.files["spark.py"] = b"changed\n"
        self.assertNotEqual(self.files["SHA256SUMS"], release.inventory(self.files))

    def test_refuse_runtime_state_and_nonportable_paths(self):
        for name in (
            ".env", ".git/config", ".git/HEAD", ".venv/bin/python", "../outside",
            "hive/var/signing.key", "hive/var/hive.sqlite3", "hive/var/private.py",
            "hive/hiveapp/templates/../file.html", "hive/hiveapp/local.db", "docs/CON.md",
            "/README.md", "README.md ", "laboratory/me.jsonl", "draft.zip", "junction/README.md",
            "tools/private.log", "tests/export.json", "docs/attachments.zip", "tools/key.pem",
        ):
            with self.subTest(name=name), self.assertRaises(ValueError):
                release.inspect(name, b"")
        for text in (
            b"-----BEGIN " + b"PRIVATE KEY-----",
            b"https://" + b"username:secret@invalid.test", b"raw\0stuff",
            b"ghp_" + b"A" * 25, b"sk-" + b"z" * 28, b"private " + b"C:/" + b"Users/" + b"someone",
            b"/home/" + b"someone/private", b"line endings\r\n",
        ):
            with self.subTest(kind="content"), self.assertRaises(ValueError):
                release.inspect("README.md", text)
        release.inspect("hive/hiveapp/test_progress.py", b"print('hello')\n")

    def test_zip_repeatable_and_clean(self):
        output = self.home / "sample.zip"
        digest = release.build(self.files, output)
        self.assertEqual(hashlib.sha256(output.read_bytes()).hexdigest(), digest)
        self.assertEqual(output.with_suffix(".zip.sha256").read_text(), digest + "  sample.zip\n")
        with self.assertRaises(ValueError):
            release.build(self.files, output)
        again = self.home / "second.zip"
        self.assertEqual(release.build(dict(reversed(self.files.items())), again), digest)
        self.assertEqual(output.read_bytes(), again.read_bytes())
        with zipfile.ZipFile(output) as archive:
            self.assertIsNone(archive.testzip())
            self.assertEqual(archive.namelist(), ["Spark/" + path for path in sorted(self.files)])
            archive.extractall(self.home)
        tree = self.home / "Spark"
        self.assertEqual(verify_release.verify(tree, fresh=True), len(self.files) - 1)
        (tree / ".git").mkdir()
        (tree / ".git/config").write_text("git metadata")
        self.assertEqual(verify_release.verify(tree, fresh=True), len(self.files) - 1)
        (tree / "data.sqlite3").touch()
        with self.assertRaises(ValueError):
            verify_release.verify(tree, fresh=True)
        self.assertEqual(verify_release.verify(tree, fresh=False), len(self.files) - 1)
        (tree / "spark.py").write_text("changed")
        with self.assertRaises(ValueError):
            verify_release.verify(tree)

    def test_invalid_inventory_rejected(self):
        for name, data in self.files.items():
            dest = self.home / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
        for name in ("../outside", "./README.md", "docs//API.md", "README.md", "readme.md", ".git/config"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                row = f"{hashlib.sha256(b'fixture'+bytes([10])).hexdigest()}  {name}\n"
                (self.home / "SHA256SUMS").write_bytes(self.files["SHA256SUMS"] + row.encode())
                verify_release.verify(self.home)


if __name__ == "__main__":
    unittest.main()
