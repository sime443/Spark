"""Small dependency executor. Steps are trusted code, inputs are data.

A cacheable step must be pure, explicitly versioned and depend only on its
declared arguments. Input values must remain unchanged for the run.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from dataclasses import dataclass
from graphlib import TopologicalSorter
from pathlib import Path
from typing import Any, Callable


def canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, ensure_ascii=True, allow_nan=False,
                      separators=(",", ":")).encode("ascii")


def _encode(value: Any) -> bytes:
    # Preserve insertion order. User-defined operations may iterate object keys.
    data = json.dumps(value, sort_keys=False, ensure_ascii=True, allow_nan=False,
                      separators=(",", ":")).encode("ascii")
    if json.loads(data) != value:
        raise ValueError("Step data must round-trip through JSON")
    return data


def fingerprint(value: Any) -> str:
    if isinstance(value, bytes):
        return "bytes:" + hashlib.sha256(value).hexdigest()
    return "json:" + hashlib.sha256(_encode(value)).hexdigest()


class TransientError(Exception):
    """A trusted, retry-safe operation reports a temporary external failure."""


@dataclass(frozen=True)
class Step:
    name: str
    deps: tuple[str, ...]
    fn: Callable[..., Any]
    version: str
    cache: bool = False
    # Must explicitly opt in. A resolver may decline when no condition changed.
    recover: Callable[[TransientError], bool] | None = None


class _Memo:
    """Transactional compact results. A damaged cache degrades to fresh work."""
    def __init__(self, path, warnings):
        self.conn = None
        self.warnings = warnings
        if path is None:
            return
        try:
            self.conn = sqlite3.connect(str(path), timeout=0.12)
            self.conn.execute("CREATE TABLE IF NOT EXISTS sg_v1 "
                              "(k TEXT PRIMARY KEY, body BLOB, checksum TEXT)")
        except sqlite3.Error as exc:
            self.disable(exc)

    def disable(self, exc):
        self.warnings.append(f"Cache unavailable ({type(exc).__name__}). Using fresh work.")
        if self.conn:
            self.conn.close()
            self.conn = None

    def get(self, key):
        if not self.conn:
            return False, None
        try:
            row = self.conn.execute("SELECT body, checksum FROM sg_v1 WHERE k=?", (key,)).fetchone()
            if row:
                data, checksum = row
                if (isinstance(data, bytes) and
                        hashlib.sha256(key.encode() + data).hexdigest() == checksum):
                    return True, json.loads(data)
                self.warnings.append("Damaged memo entry ignored.")
        except sqlite3.Error as exc:
            self.disable(exc)
        except (ValueError, RecursionError):
            self.warnings.append("Unreadable memo entry ignored.")
        return False, None

    def put(self, key, data):
        if self.conn and len(data) <= 65536:
            try:
                self.conn.execute("INSERT OR REPLACE INTO sg_v1 VALUES (?,?,?)",
                                  (key, data, hashlib.sha256(key.encode()+data).hexdigest()))
            except sqlite3.Error as exc:
                self.disable(exc)

    def close(self):
        if self.conn:
            try:
                if self.conn.in_transaction:
                    # Bound persistent history by insertion order, without writes on hits.
                    self.conn.execute("DELETE FROM sg_v1 WHERE rowid <= "
                                      "(SELECT rowid FROM sg_v1 ORDER BY rowid DESC LIMIT 1 OFFSET 1024)")
                self.conn.commit()
                self.conn.close()
            except sqlite3.Error as exc:
                self.disable(exc)


class Graph:
    """Evaluate the ancestors of one target. Input loaders run at most once.

    Values are JSON data (or raw bytes for inputs). Step return values must
    round-trip through JSON, including object keys. Cache keys include ordered
    dependency identities transitively, even when intermediate values match.
    """
    def __init__(self, namespace: str, inputs: dict[str, Callable], steps: list[Step]):
        if not namespace:
            raise ValueError("Provide a graph namespace")
        self.namespace, self.inputs = namespace, dict(inputs)
        self.steps = {s.name: s for s in steps}
        if len(self.steps) != len(steps) or self.steps.keys() & self.inputs.keys():
            raise ValueError("Repeated node name")
        if any(not s.version or not s.name for s in steps):
            raise ValueError("Every step needs a name and a version")
        # Even a non-persisted step may influence a cached descendant.
        self.edges = {s.name: s.deps for s in steps}

    def _plan(self, target):
        pending, edges = [target], {}
        while pending:
            name = pending.pop()
            if name in edges:
                continue
            if name not in self.steps and name not in self.inputs:
                raise ValueError(f"Unknown dependency {name}")
            deps = self.edges.get(name, ())
            edges[name] = deps
            pending.extend(reversed(deps))
        return list(TopologicalSorter(edges).static_order())

    def run(self, target: str, db: Path | None = None) -> dict:
        start = time.perf_counter_ns()
        plan = self._plan(target)  # Validate before opening the store or calling loaders.
        events, warnings, values, keys, blocked = [], [], {}, {}, set()
        stats = dict(executed=0, reused=0, retries=0, bytes_read=0, loaded=0, blocked=0)
        memo = _Memo(db if any(n in self.steps and self.steps[n].cache for n in plan) else None, warnings)
        try:
            for name in plan:
                step = self.steps.get(name)
                deps = step.deps if step else ()
                if blocked.intersection(deps):
                    blocked.add(name)
                    events.append(dict(name=name, action="blocked", reason="Dependency failed"))
                    continue
                if not step:
                    try:
                        value = self.inputs[name]()
                        values[name] = value
                        stats["loaded"] += 1
                        if isinstance(value, bytes):
                            stats["bytes_read"] += len(value)
                        if memo.conn:
                            keys[name] = fingerprint(value)
                    except Exception as exc:
                        blocked.add(name)
                        events.append(dict(name=name, action="error", reason=type(exc).__name__))
                    continue
                event = {"name": name, "deps": list(deps), "action": "executed",
                         "reason": "Direct evaluation", "retries": 0}
                events.append(event)
                if memo.conn:
                    keys[name] = key = fingerprint(
                        ["sg-2", self.namespace, name, step.version,
                         [[d, keys[d]] for d in deps]])
                    event["key"] = key[5:17]
                    event["reason"] = "Cheap step, always recomputed"
                    if step.cache:
                        hit, result = memo.get(key)
                        if hit:
                            event.update(action="reused", reason="Same inputs and rule version")
                            values[name] = result
                            stats["reused"] += 1
                            continue
                        event["reason"] = "No matching result"
                stats["executed"] += 1
                try:
                    args = [values[d] for d in deps]
                    try:
                        result = step.fn(*args)
                    except TransientError as exc:
                        if not step.recover or step.recover(exc) is not True:
                            raise
                        stats["retries"] += 1
                        event["retries"] = 1
                        result = step.fn(*args)
                    if memo.conn and step.cache:
                        memo.put(key, _encode(result))
                    elif memo.conn and name != target:
                        # A live, uncached dependency can return different data on
                        # identical parameters. Its value must influence its children.
                        keys[name] = fingerprint([keys[name], fingerprint(result)])
                    values[name] = result
                except Exception as exc:
                    blocked.add(name)
                    event.update(action="error", reason=type(exc).__name__)
        finally:
            memo.close()
        stats["blocked"] = len(blocked)
        stats["elapsed_ms"] = round((time.perf_counter_ns()-start)/1e6, 5)
        return {"result": values.get(target), "ok": target not in blocked,
                "events": events, "stats": stats, "warnings": warnings}
