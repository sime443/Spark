"""SQLite snapshots. Only restore trusted backups kept under the operator's control."""
import hashlib
import os
import shutil
import sqlite3
import time
from contextlib import closing, ExitStack


class RecoveryError(ValueError):
    pass


# Verify without initializing Django, reading a signing key or touching the live instance.
# Only require the additions a snapshot declares. Older releases gain them during restore.
ADDITIONS = {
    "0013_agents": {
        "hiveapp_agent": "id account_id sponsor_id name provider label destination created retired",
        "hiveapp_agentrun": (
            "id agent_id task_id version requester_id prompt context created status dispatched "
            "responded reply shared decided note cancelled_by_id cancelled failed"
        ),
    },
    "0014_notebook": {
        "hiveapp_notebookentry": "id author_id task_id body created updated shared version reply_to_id",
    },
    "0015_collaboration": {
        "hiveapp_activity": "client_ref",
        "hiveapp_readposition": "room_through",
    },
    "0016_exchange": {
        "hiveapp_exchangereceipt": (
            "id packet_id direction type brick_id version actor_id finding_id problem_id credit digest created"
        ),
    },
    "0017_workshop": {
        "hiveapp_workshop": (
            "id task_id owner_id version revision example question excerpt first second created updated cancelled finding_id"
        ),
        "hiveapp_workshopstep": "id workshop_id role run_id answer completed",
    },
}


def _check_exchange(db):
    """Keep the one-proposal and one-origin rules intact across installation moves."""
    table = "hiveapp_exchangereceipt"
    # This release migrates using the pinned framework. Fail closed if its
    # named check, or a partial uniqueness predicate, changed under the same name.
    schema, = db.execute("SELECT sql FROM sqlite_master WHERE name=? AND type='table'", (table,)).fetchone()
    guard = """CONSTRAINT "exchange_matches_packet" CHECK (("direction" IN ('sent', 'received') AND
        (("finding_id" IS NULL AND "problem_id" IS NULL AND "type" = 'problem') OR
        ("finding_id" IS NOT NULL AND "problem_id" IS NOT NULL AND "type" = 'proposal'))))"""
    if " ".join(guard.split()) not in " ".join(schema.split()):
        raise RecoveryError("Exchange receipt type rules are missing or changed.")
    partial = {
        "one_export_per_problem_version": (("brick_id", "version"), "sent", "problem"),
        "one_problem_source_per_task": (("brick_id",), "received", "problem"),
        "one_return_per_problem": (("problem_id",), "received", "proposal"),
    }
    singles = set()
    for name, filtered in db.execute(
        'SELECT name, partial FROM pragma_index_list(?) WHERE "unique"=1', (table,)
    ):
        columns = tuple(row[0] for row in db.execute("SELECT name FROM pragma_index_info(?) ORDER BY seqno", (name,)))
        if not filtered:
            singles.add(columns)
        elif name in partial:
            expected, direction, kind = partial[name]
            definition, = db.execute("SELECT sql FROM sqlite_master WHERE name=? AND type='index'", (name,)).fetchone()
            condition = f"""("direction" = '{direction}' AND "type" = '{kind}')"""
            if columns == expected and (definition or "").partition(" WHERE ")[2] == condition:
                del partial[name]
    if partial or not {("packet_id",), ("finding_id",)} <= singles:
        raise RecoveryError("Exchange receipt uniqueness rules are missing or changed.")
    links = set(db.execute('SELECT "from", "table", "to" FROM pragma_foreign_key_list(?)', (table,)))
    if links != {("actor_id", "auth_user", "id"), ("brick_id", "hiveapp_brick", "id"),
                 ("finding_id", "hiveapp_finding", "id"), ("problem_id", table, "id")}:
        raise RecoveryError("Exchange receipt links are missing or changed.")


def _check_workshops(db):
    """Validate the saved brief and its dependencies without loading any private text into Python."""
    # Start at the parent so an empty workshop is visible too. The SQLite uniqueness
    # constraint alone only prevents duplicate roles, not missing ones.
    if db.execute("""
        SELECT 1 FROM hiveapp_workshop w
        LEFT JOIN hiveapp_workshopstep s ON s.workshop_id = w.id
        GROUP BY w.id
        HAVING COUNT(s.id) <> 4 OR COUNT(DISTINCT CASE
            WHEN s.role IN ('first','second','challenge','handoff') THEN s.role END) <> 4
        LIMIT 1
    """).fetchone():
        raise RecoveryError("A workshop must contain all four roles exactly once.")

    # The task may have changed hands or been reviewed since this workshop.
    # Compare against the original owner, never the task's current assignee.
    if db.execute("""
        SELECT 1 FROM hiveapp_workshop w
        JOIN hiveapp_brick b ON b.id = w.task_id
        LEFT JOIN hiveapp_finding f ON f.id = w.finding_id
        WHERE w.example NOT IN (0,1) OR w.version < 1 OR w.version > b.version OR w.revision < 1
           OR (w.finding_id IS NOT NULL AND (
               w.example OR w.cancelled IS NOT NULL OR f.brick_id IS NOT w.task_id OR f.author_id IS NOT w.owner_id
           ))
        LIMIT 1
    """).fetchone():
        raise RecoveryError("A workshop version or submitted finding is inconsistent with its original task or owner.")

    if db.execute("""
        SELECT 1 FROM hiveapp_workshopstep s
        JOIN hiveapp_workshop w ON w.id = s.workshop_id
        WHERE ((w.example OR w.finding_id IS NOT NULL) AND s.completed IS NULL)
           OR (s.completed IS NULL) <> (s.answer = '')
           OR (s.completed IS NOT NULL AND (trim(s.answer) = '' OR length(s.answer) > 1200))
           OR (s.role IN ('challenge','handoff') AND (s.completed IS NOT NULL OR s.run_id IS NOT NULL)
               AND EXISTS (
                   SELECT 1 FROM hiveapp_workshopstep p
                   WHERE p.workshop_id = w.id AND p.completed IS NULL
                     AND (p.role IN ('first','second') OR (s.role = 'handoff' AND p.role = 'challenge'))
               ))
        LIMIT 1
    """).fetchone():
        raise RecoveryError("A workshop note or its prerequisite is missing or invalid.")

    # Closing cancels only private requests. Shared proposals can still await a
    # decision, and a cancelled or failed request can have a later manual answer.
    if db.execute("""
        SELECT 1 FROM hiveapp_workshopstep s
        JOIN hiveapp_workshop w ON w.id = s.workshop_id
        LEFT JOIN hiveapp_agentrun r ON r.id = s.run_id
        WHERE s.run_id IS NOT NULL AND (
            w.example OR r.task_id IS NOT w.task_id OR r.version IS NOT w.version OR r.requester_id IS NOT w.owner_id
            OR r.status NOT IN ('requested','sending','waiting','draft','proposed','used','declined','cancelled','failed')
            OR (r.shared IS NOT NULL) <> (r.status IN ('proposed','used','declined'))
            OR (w.cancelled IS NOT NULL AND r.status IN ('requested','sending','waiting','draft'))
            OR (s.completed IS NOT NULL AND r.status NOT IN ('used','declined','cancelled','failed'))
        )
        LIMIT 1
    """).fetchone():
        raise RecoveryError("A workshop request has an inconsistent task, version, requester or state.")


def _check_database(db):
    if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
        raise RecoveryError("SQLite integrity check failed.")
    if db.execute("PRAGMA foreign_key_check").fetchone():
        raise RecoveryError("SQLite foreign key check failed.")
    required = {
        "auth_user", "django_session", "django_migrations", "hiveapp_brick",
        "hiveapp_finding", "hiveapp_attachment", "hiveapp_invitation", "hiveapp_peercheck",
        "hiveapp_activity", "hiveapp_readposition",
    }
    tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if not required <= tables:
        raise RecoveryError("This is not a supported Spark database.")
    applied = {row[0] for row in db.execute("SELECT name FROM django_migrations WHERE app='hiveapp'")}
    previous = "0012_peer_check"
    if previous not in applied:
        raise RecoveryError("This is not a supported Spark database.")
    for migration, additions in ADDITIONS.items():
        if migration in applied and previous not in applied:
            raise RecoveryError("Incomplete Spark migration history.")
        for table, added in additions.items():
            fields = set(added.split())
            actual = {row[0] for row in db.execute("SELECT name FROM pragma_table_info(?)", (table,))}
            expected = fields if migration in applied else set()
            if fields.intersection(actual) != expected:
                raise RecoveryError(f"Spark schema does not match the recorded migration {migration}.")
        previous = migration
    if "0016_exchange" in applied:
        _check_exchange(db)
    if "0017_workshop" in applied:
        _check_workshops(db)


def check_database(path, *, snapshot=False):
    """Read live WAL state normally. A completed backup must be self-contained."""
    if not path.is_file() or path.is_symlink():
        raise RecoveryError("Expected an existing regular Spark database file.")
    uri = path.resolve().as_uri() + "?mode=ro" + ("&immutable=1" if snapshot else "")
    with closing(sqlite3.connect(uri, uri=True, timeout=12)) as db:
        _check_database(db)


def checksum_path(snapshot):
    return snapshot.with_name(snapshot.name + ".sha256")


def _hash(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _ensure_standalone(path):
    for extension in ("-wal", "-shm", "-journal"):
        if os.path.lexists(str(path) + extension):
            raise RecoveryError("Unexpected SQLite side files. Use the original standalone snapshot.")


def verify(snapshot):
    if not snapshot.is_file() or snapshot.is_symlink():
        raise RecoveryError("Supply the original snapshot file.")
    _ensure_standalone(snapshot)
    digest = checksum_path(snapshot)
    if not digest.is_file() or digest.is_symlink() or digest.stat().st_size != 65:
        raise RecoveryError("Keep the matching .sha256 file alongside the snapshot.")
    expected = _hash(snapshot)
    if digest.read_bytes() != (expected + "\n").encode("ascii"):
        raise RecoveryError("Snapshot checksum mismatch. Keep this copy offline and try another backup.")
    check_database(snapshot, snapshot=True)
    return expected


def backup(source, destination):
    """Include committed WAL content. Publish a checksum only after the standalone DB passes."""
    if not source.is_file() or source.is_symlink():
        raise RecoveryError("Initialize a regular Spark database first.")
    digest = checksum_path(destination)
    _ensure_standalone(destination)
    if os.path.lexists(destination) or os.path.lexists(digest):
        raise RecoveryError("Use a new snapshot name. Existing files are never replaced.")

    last_progress = time.monotonic()

    def check_busy(status, remaining, total):
        nonlocal last_progress
        if status in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
            if time.monotonic() - last_progress > 15:
                raise RecoveryError("Database remained busy. Try again when it is idle.")
        else:
            last_progress = time.monotonic()

    with ExitStack() as cleanup:
        destination.touch(mode=0o600, exist_ok=False)
        cleanup.callback(destination.unlink, missing_ok=True)
        uri = source.resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, timeout=12)) as live:
            with closing(sqlite3.connect(destination)) as copy:
                live.backup(copy, pages=256, progress=check_busy)
                if copy.execute("PRAGMA journal_mode=DELETE").fetchone()[0] != "delete":
                    raise RecoveryError("Could not make a standalone snapshot.")
        _ensure_standalone(destination)
        check_database(destination, snapshot=True)
        digest.touch(mode=0o600, exist_ok=False)
        cleanup.callback(digest.unlink, missing_ok=True)
        digest.write_bytes((_hash(destination) + "\n").encode("ascii"))
        cleanup.pop_all()


def copy_for_restore(snapshot, directory):
    """Create a fresh, quarantined copy. The caller completes migration and validates it."""
    if os.path.lexists(directory):
        raise RecoveryError("Restore requires a brand new data directory.")
    expected = verify(snapshot)
    directory.mkdir(mode=0o700)
    marker = directory / ".restore-incomplete"
    marker.touch(mode=0o600, exist_ok=False)
    target = directory / "hive.sqlite3"
    target.touch(mode=0o600, exist_ok=False)
    with snapshot.open("rb") as old, target.open("wb") as new:
        shutil.copyfileobj(old, new)
    if _hash(target) != expected:
        raise RecoveryError("Snapshot changed while restoring. Discard the incomplete copy.")
    with closing(sqlite3.connect(target)) as db:
        with db:
            db.execute("DELETE FROM django_session")
            db.execute("UPDATE hiveapp_invitation SET revoked=1 WHERE consumed IS NULL")
    return marker
