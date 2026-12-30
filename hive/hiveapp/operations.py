"""Operator actions. Only start may bind a port, and only fresh copies get migrations."""
import os
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

import django
from django.apps import apps
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.db import connection, connections
from django.db.migrations.exceptions import InconsistentMigrationHistory
from django.db.migrations.executor import MigrationExecutor
from django.test import Client
from django.utils import timezone

from . import recovery
from .deployment import data_directory, generate_key, parse_origin, parse_port, require_private

BASE = Path(__file__).resolve().parent.parent


def _check_schema():
    executor = MigrationExecutor(connection)
    try:
        executor.loader.check_consistent_history(connection)
    except InconsistentMigrationHistory:
        raise ImproperlyConfigured("Inconsistent migration history. Recover a verified backup.") from None
    if set(executor.loader.applied_migrations) - set(executor.loader.disk_migrations):
        raise ImproperlyConfigured("This database has migrations unknown to this copy. Use the matching release.")
    if executor.migration_plan(executor.loader.graph.leaf_nodes()):
        raise ImproperlyConfigured(
            "Migrations pending. Back up first, then restore into a new directory to upgrade."
        )
    with connection.cursor() as cursor:
        for model in apps.get_models(include_auto_created=True):
            meta = model._meta
            if not meta.managed or meta.proxy:
                continue
            columns = connection.introspection.get_table_description(cursor, meta.db_table)
            if not {field.column for field in meta.local_fields} <= {field.name for field in columns}:
                raise ImproperlyConfigured("A Spark table is missing columns. Recover a verified backup.")


def _check_app():
    from .workspace import build_id

    if not build_id():
        raise ImproperlyConfigured("The shared workspace is missing. Recover a verified backup.")
    users = get_user_model().objects
    ready = any(user.has_usable_password() for user in users.filter(is_active=True, is_staff=True))
    if not ready and (settings.PUBLIC_ORIGIN or users.exists()):
        raise ImproperlyConfigured(
            "An active owner is required. Complete first setup in loopback mode before enabling HTTPS."
        )

    # Exercise the sign-in entry point without opening a socket or logging anyone in.
    host = urlsplit(settings.PUBLIC_ORIGIN).netloc or f"127.0.0.1:{settings.PORT}"
    client = Client(HTTP_HOST=host)
    secure = bool(settings.PUBLIC_ORIGIN)
    session = client.get("/api/v1/session/", secure=secure)
    if (session.status_code != 200 or session.json().get("api") != "spark.v1"
            or client.get("/api/v1/tasks/", secure=secure).status_code != 401):
        raise ImproperlyConfigured("The data interface sign-in check failed.")
    if settings.INTERFACE == "data":
        if client.get("/", secure=secure).status_code != 404:
            raise ImproperlyConfigured("The web interface is still mounted in data mode.")
        return ready
    from . import nectar, views
    if any(not (nectar.DIST / name).is_file() for name in nectar.FILES):
        raise ImproperlyConfigured("Workspace assets are missing. Re-extract the full release.")
    page = client.get("/login/" if ready else "/setup/", secure=secure)
    if page.status_code != 200 or client.get("/", secure=secure).status_code != 302:
        raise ImproperlyConfigured("The private sign-in check failed.")
    for asset in views.ASSET_FILES:
        response = client.get("/assets/" + asset, secure=secure)
        response.close()
        if response.status_code != 200:
            raise ImproperlyConfigured("An account or workspace asset is missing.")
    return ready


def prepare(action):
    """Validate before opening Django's read/write connection to an existing installation."""
    directory = data_directory(BASE)
    database = directory / "hive.sqlite3"
    origin = parse_origin(os.environ.get("HIVE_PUBLIC_ORIGIN", ""))
    parse_port(os.environ.get("HIVE_PORT", "4190"))
    fresh = not os.path.lexists(database)
    restoring = action == "restore"
    marker = directory / (".restore-incomplete" if restoring else ".setup-incomplete")
    if not restoring and (marker.exists() or (directory / ".restore-incomplete").exists()):
        raise ImproperlyConfigured("Incomplete setup or restore. Keep this copy offline and use a new directory.")
    if fresh:
        if action != "setup":
            raise ImproperlyConfigured("No Spark database found. Check HIVE_DATA_DIR or run setup first.")
        if origin:
            raise ImproperlyConfigured("Unset HIVE_PUBLIC_ORIGIN for first setup. Create the owner locally.")
        if directory.exists() and any(directory.iterdir()):
            raise ImproperlyConfigured("Use an empty, private data directory for a new installation.")
    else:
        require_private(directory)
        require_private(database)
        recovery.check_database(database)

    os.environ["DJANGO_SETTINGS_MODULE"] = "hiveapp.settings"
    django.setup()
    try:
        if fresh:
            marker.touch(mode=0o600, exist_ok=False)
            database.touch(mode=0o600, exist_ok=False)
        if fresh or restoring:
            call_command("migrate", interactive=False, verbosity=0)
            if restoring:
                # The sponsor may already have sent it, or permission may have been
                # withdrawn since this snapshot. This also applies to copy/paste.
                from .agent_work import PRIVATE
                runs = apps.get_model("hiveapp", "AgentRun")
                runs.objects.filter(status__in=PRIVATE).update(
                    status="cancelled", cancelled=timezone.now(), cancelled_by=None
                )
            with connection.cursor() as cursor:
                if cursor.execute("PRAGMA journal_mode=WAL").fetchone()[0] != "wal":
                    raise ImproperlyConfigured("Spark needs a local filesystem with SQLite WAL support.")
            recovery.check_database(database)
        with tempfile.TemporaryFile(dir=directory):
            pass
        call_command("check", verbosity=0)
        _check_schema()
        ready = _check_app()
        if fresh or restoring:
            marker.unlink()
        if settings.INTERFACE == "data":
            print("OK   Database, migrations and data-only API. Web interface disabled.")
        else:
            print("OK   Database, migrations, workspace assets and private sign-in.")
        print(f"OK   Loopback 127.0.0.1:{settings.PORT}"
              + (f" behind {origin}" if origin else " only"))
        hint = "using spark_client.py" if settings.INTERFACE == "data" else "at /setup/"
        print("OK   Owner present." if ready else f"NEXT Create the first owner {hint} once Spark is running locally.")
    finally:
        connections.close_all()


def _restore(snapshot, directory):
    parse_port(os.environ.get("HIVE_PORT", "4190"))
    recovery.copy_for_restore(snapshot, directory)
    generate_key(directory)
    os.environ["HIVE_DATA_DIR"] = str(directory)
    os.environ["HIVE_PUBLIC_ORIGIN"] = ""
    os.environ.pop("HIVE_SECRET_KEY", None)
    prepare("restore")
    print("OK   New signing key. Sessions, unused invitations and pending dispatches invalidated.")


def run(args):
    if args.action == "backup":
        recovery.backup(data_directory(BASE) / "hive.sqlite3", args.snapshot.absolute())
        print("OK   Standalone backup verified. Protect the database and matching .sha256 file together.")
    elif args.action == "verify":
        recovery.verify(args.snapshot)
        print("OK   Checksum, SQLite integrity, foreign keys and Spark database identity.")
    elif args.action == "restore":
        _restore(args.snapshot, args.directory.absolute())
        print("NEXT Check private access before switching HIVE_DATA_DIR to the new path. See docs/OPERATIONS.md.")
    elif args.action == "rehearse":
        with tempfile.TemporaryDirectory(prefix="spark-rehearsal-", dir=args.snapshot.absolute().parent) as scratch:
            _restore(args.snapshot, Path(scratch) / "recovery")
        print("OK   Recovery rehearsal complete. The temporary copy has been removed.")
    elif args.action == "start":
        from serve import main
        main()
    else:
        prepare(args.action)
        if args.action == "setup":
            print("NEXT Run the start command when ready. Setup did not start a server.")
