"""Use an isolated file database so threaded tests exercise real SQLite writer locks."""
import os
import secrets
import tempfile
from pathlib import Path

_test_dir = tempfile.TemporaryDirectory(prefix="hive-test-")
os.environ["HIVE_DATA_DIR"] = _test_dir.name
os.environ["HIVE_PUBLIC_ORIGIN"] = ""
os.environ["HIVE_PORT"] = "4190"
os.environ["HIVE_SECRET_KEY"] = secrets.token_urlsafe(55)

from .settings import *  # noqa: F403

DATABASES["default"]["TEST"] = {"NAME": Path(_test_dir.name) / "test.sqlite3"}
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
