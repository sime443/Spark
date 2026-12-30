"""Private, read-only retrieval followed by explicit, source-bound user choices."""

import json
import os
from pathlib import Path
import re
import subprocess
import sys
from threading import Lock
from uuid import uuid4

from . import connections, work
from .models import Brick, HistoryDecision, SolutionLink
from .structured_graph import learning, model_rank
from .structured_graph.fusion_common import source_lists, unique
from .structured_graph.learn_common import rank as rank_suggestions
from .structured_graph.term_vectors import checked_batch
from .workspace import build_id

_MODEL_LOCK = Lock()
_LABELS = {
    "new": "Create new",
    "reuse": "Reuse",
    "extend": "Extend",
    "branch": "Branch",
}


def model_configured():
    return bool(os.environ.get("SPARK_QWEN_GGUF"))


def ask_model(pairs):
    """No daemon. One explicit request, one core, no titles in argv or logs."""
    if (
        not pairs
        or len(pairs) > 32
        or not model_configured()
        or not all(
            0 < len(t) <= 160 and t.isascii() and t.isprintable()
            for _, a, b in pairs
            for t in (a, b)
        )
        or not _MODEL_LOCK.acquire(blocking=False)
    ):
        return None
    try:
        private_env = {
            k: v
            for k, v in os.environ.items()
            if k.upper()
            in {
                "SPARK_QWEN_GGUF",
                "SYSTEMROOT",
                "WINDIR",
                "TEMP",
                "TMP",
                "PATH",
                "LANG",
                "HOME",
                "USERPROFILE",
            }
        }
        private_env.update(
            OPENBLAS_NUM_THREADS="1",
            OMP_NUM_THREADS="1",
            MKL_NUM_THREADS="1",
            PYTHONNOUSERSITE="1",
        )
        script = Path(__file__).parent / "structured_graph" / "model_worker.py"
        run = subprocess.run(
            [os.environ.get("SPARK_QWEN_PYTHON") or sys.executable, "-B", str(script)],
            input=json.dumps(pairs).encode(),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=45,
            check=True,
            env=private_env,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return checked_batch(pairs, json.loads(run.stdout))
    except (OSError, ValueError, TypeError, subprocess.SubprocessError):
        pass
    finally:
        _MODEL_LOCK.release()
    return None


class Catalog:
    def __init__(self, parent):
        root = build_id()
        ids = work.scope_rows(root)
        rows = (
            Brick.objects.filter(pk__in=ids, archived_at=None)
            .exclude(pk=parent.pk)
            .exclude(state="group")
            .only(
                "pk",
                "title",
                "criteria",
                "state",
                "project",
                "version",
                "branch_of_id",
                "reuse_id",
                "source_id",
            )
        )
        self.tasks = {r.pk: r for r in rows}
        self.titles = {k: r.title for k, r in self.tasks.items()}
        accepted = dict(
            connections.accepted(list(self.tasks))
            .order_by("pk")
            .values_list("pk", "brick_id")
        )
        self.results = {i: f for f, i in accepted.items()}
        self.open = [
            i for i, r in self.tasks.items() if r.state in ("open", "working", "review")
        ]
        solution, branch = set(), set()
        for row in self.tasks.values():
            if row.branch_of_id in self.tasks:
                branch.add((row.branch_of_id, row.pk))
            for result in (row.reuse_id, row.source_id):
                if result in accepted:
                    solution.add((accepted[result], row.pk))
            for task, result in re.findall(
                r"^Based on task #(\d{1,20}) · result #(\d{1,20})$", row.criteria, re.M
            ):
                if accepted.get(int(result)) == int(task):
                    solution.add((int(task), row.pk))
        for result, task in SolutionLink.objects.filter(
            task_id__in=list(self.tasks), result_id__in=list(accepted)
        ).values_list("result_id", "task_id"):
            solution.add((accepted[result], task))
        self.links = {"solution": sorted(solution), "branch": sorted(branch)}
        self.can_branch = parent.pk == root

    def snapshot(self, i):
        row = self.tasks[i]
        return dict(
            id=i,
            title=row.title,
            version=row.version,
            state=row.state,
            project=row.project,
            result=self.results.get(i),
        )

    def suggest(self, item, use_model=False):
        title = item["title"]
        pools = {"solution": sorted(self.results, reverse=True)}
        if self.can_branch and not item["group"]:
            pools["branch"] = sorted(self.open, reverse=True)
        sources = {
            kind: source_lists(title, pool, self.titles, self.links[kind], kind)
            for kind, pool in pools.items()
        }
        method = "AB"
        affinities = {}
        if use_model:
            # Keep both non-model lists eligible, even if the worker has to stop at 32 pairs.
            candidates = {
                k: unique(sources[k]["A"] + sources[k]["B"] + pool)
                for k, pool in pools.items()
            }
            pair_ids = [
                (k, ids[pos])
                for pos in range(32)
                for k, ids in candidates.items()
                if pos < len(ids)
            ][:32]
            values = ask_model([(k, title, self.titles[i]) for k, i in pair_ids])
            if values is not None:
                affinities = {
                    i: matches
                    for (k, i), matches in zip(pair_ids, values.affinities, strict=True)
                    if k == "solution"
                }
                for kind in pools:
                    margins = {
                        i: v
                        for (k, i), v in zip(pair_ids, values.scores, strict=True)
                        if k == kind
                    }
                    model_picks = model_rank.recommend(
                        title,
                        list(margins),
                        self.titles,
                        [],
                        kind,
                        margins=margins,
                        limit=4 if kind == "solution" else 3,
                    )
                    sources[kind]["C"] = [p["id"] for p in model_picks]
                method = "ABC"
        ranked = []
        for kind, pool in pools.items():
            rows = rank_suggestions(
                title,
                pool,
                self.titles,
                self.links[kind],
                kind,
                sources[kind],
                affinities,
                learning.choose,
            )
            for rank, row in enumerate(rows, 1):
                ranked.append(dict(**row, rank=rank))
        item.update(
            matches=[
                dict(
                    **self.snapshot(r["id"]),
                    reason=r["reason"],
                    strong=r["strong"],
                    rank=r["rank"],
                    signals=r["signals"],
                )
                for r in ranked
            ],
            method=method,
            query=title,
            choice="new",
            selected=None,
            mode="new",
            label="Create new",
            strong=any(r["strong"] for r in ranked),
        )
        item.setdefault("receipt", str(uuid4()))
        if item["strong"]:
            item["choice"] = ""
        return method

    def choose(self, item):
        value = item["choice"]
        item.update(selected=None, mode="new", label="Create new")
        if value == "new":
            return
        for match in item["matches"]:
            allowed = (
                (["extend"] if item["group"] else ["reuse", "extend"])
                if match["result"]
                else ["branch"]
            )
            for mode in allowed:
                if value != f"{mode}:{match['id']}":
                    continue
                i = match["id"]
                if (
                    item["query"] != item["title"]
                    or i not in self.tasks
                    or any(match[k] != v for k, v in self.snapshot(i).items())
                    or (
                        mode == "branch"
                        and (not self.can_branch or i not in self.open or item["group"])
                    )
                ):
                    raise work.WorkError(
                        "The title or source changed. Check past work again.", 409
                    )
                item.update(selected=match, mode=mode, label=_LABELS[mode])
                return
        raise work.WorkError("Choose a source from the displayed suggestions.")


def remember(item, child):
    match = item["selected"] or {}
    HistoryDecision.objects.create(
        receipt=item["receipt"],
        action=item["mode"],
        offered={
            "method": item["method"],
            "policy": f"{learning.METHOD}-v0.20"
            if item["method"] == "ABC"
            else "title-graph-v0.17",
            "solutions": [m["id"] for m in item["matches"] if m["result"]],
            "active": [m["id"] for m in item["matches"] if not m["result"]],
            "positions": {str(m["id"]): m["signals"] for m in item["matches"]},
        },
        source_id=match.get("id"),
        result_id=match.get("result"),
        task_id=child.pk if child else None,
    )
