"""A private project path, plus bounded snapshots for the replay controls."""
from django.db import transaction
from django.db.models import Count, Max, Q
from django.utils.crypto import salted_hmac

from .connections import can_link, hearts, links
from .models import Activity, Brick, Finding, NotebookEntry, PeerCheck, ReadPosition
from .workspace import build_id
from .work import board_rows, task_stage


HISTORY_LIMIT = 80


def viewer_key(actor):
    """Partition browser read positions by account and installation. Never used for access."""
    identifier = f"{actor.pk}/{actor.date_joined.isoformat()}"
    return salted_hmac("spark.galaxy.cursor", identifier, algorithm="sha256").hexdigest()[:32]


def revision():
    return Activity.objects.order_by("-pk").values_list("pk", flat=True).first() or 0


def excerpt(text):
    return text[:237].rstrip() + "…" if len(text) > 240 else text


def result_previews(task_ids, recent):
    since = recent[-1].created if recent else None
    results = Finding.objects.filter(brick_id__in=task_ids)
    earlier = results.filter(created__lt=since) if since else results
    last_per_task = earlier.order_by().values("brick_id").annotate(last=Max("pk")).values("last")
    window = Q(pk__in=last_per_task)
    if since:
        window |= Q(created__gte=since)
    markers = {}
    for event in recent:
        delta = event.transition or {}
        if delta.get("finding"):
            action = "submitted" if delta["after"]["state"] == Brick.State.REVIEW else "reviewed"
            markers[delta["finding"], action] = event.pk
    rows = results.filter(window).order_by("pk").values(
        "pk", "brick_id", "author__username", "summary", "created", "decision", "note", "reviewer__username",
        "reviewed", "exchange_receipt__direction", "exchange_receipt__credit")
    return [{"id": r["pk"], "task": r["brick_id"], "author": r["author__username"], "summary": excerpt(r["summary"]),
             "created": r["created"].isoformat(), "decision": r["decision"], "note": excerpt(r["note"]),
             "outsideCredit": (r["exchange_receipt__credit"]
                               if r["exchange_receipt__direction"] == "received" else None),
             "reviewer": r["reviewer__username"] or "", "reviewed": r["reviewed"].isoformat() if r["reviewed"] else None,
             "submittedStep": markers.get((r["pk"], "submitted")), "reviewStep": markers.get((r["pk"], "reviewed"))} for r in rows]


@transaction.atomic
def load_progress(query, actor=None):
    root = build_id()
    rows = board_rows(root) if root is not None else []
    roots = {}
    goals = []
    for task in rows:
        if task.parent_id is None:
            goals.append({"id": task.pk, "title": task.title})
            roots[task.pk] = task.pk
        else:
            roots[task.pk] = roots[task.parent_id]
    focus = next((row.pk for row in rows if str(row.pk) == query.get("focus")), None)
    goal = roots[focus] if focus else next((g["id"] for g in goals if str(g["id"]) == query.get("goal")),
                                          goals[0]["id"] if goals else None)
    tasks = []
    counts = {state: 0 for state in (Brick.State.OPEN, Brick.State.WORKING, Brick.State.REVIEW, Brick.State.DONE)}
    for row in rows:
        if roots[row.pk] != goal:
            continue
        source = {"task": row.source.brick_id, "finding": row.source_id} if row.source_id else None
        tasks.append({"id": row.pk, "parent": row.parent_id, "title": row.title, "criteria": row.criteria,
                      "source": source, "project": row.project, "branch": row.branch_of_id, "reuse": row.reuse_id,
                      "canLink": can_link(actor, row), **task_stage(row)})
        if not row.archived_at and row.state in counts:
            counts[row.state] += 1
    task_ids = [t["id"] for t in tasks]
    activity = Activity.objects.filter(brick_id__in=task_ids)
    recent = list(activity.select_related("actor").order_by("-pk")[:HISTORY_LIMIT])
    history = [{"id": e.pk, "task": e.brick_id, "actor": e.actor.username, "action": e.text,
                "at": e.created.isoformat(), "delta": e.transition} for e in reversed(recent)]
    # A retrospective is saved with the design task's real creation event.
    # Older events keep only the fields used for navigation, never evidence or drafts.
    context = next((e.transition["milestones"] for e in recent
                    if (e.transition or {}).get("milestones")), None)
    if not context and len(recent) == HISTORY_LIMIT:
        note = activity.filter(transition__has_key="milestones").order_by("-pk").values_list(
            "transition", flat=True).first()
        context = (note or {}).get("milestones")
    path = {}
    if actor is not None:
        counts_by_task = {r["task_id"]: r for r in NotebookEntry.objects.filter(
            Q(shared__isnull=False) | Q(author=actor), task_id__in=task_ids,
        ).values("task_id").annotate(
            sharedNoteCount=Count("pk", filter=Q(shared__isnull=False)),
            myNoteCount=Count("pk", filter=Q(author=actor, shared__isnull=True)),
        )}
        origins = {brick_id: delta["messageId"] for brick_id, delta in activity.filter(
            transition__kind="origin").values_list("brick_id", "transition")
            if isinstance(delta.get("messageId"), int)}
        for task in tasks:
            if task["id"] in origins:
                task["fromMessage"] = origins[task["id"]]
            notes = counts_by_task.get(task["id"], {})
            task.update(sharedNoteCount=notes.get("sharedNoteCount", 0), myNoteCount=notes.get("myNoteCount", 0))
        path["peerStages"] = {
            str(check.result.brick_id): check.stage
            for check in PeerCheck.objects.filter(
                result__brick_id__in=task_ids,
                result__decision=Finding.Decision.PENDING,
                result__brick__archived_at=None,
            ).select_related("result").annotate(handoff_cancelled=Q(pk__in=PeerCheck.cancellations()))
        }
        path["connections"] = links(task_ids)
        path["hearts"] = hearts(actor, task_ids)
        path["through"] = ReadPosition.objects.filter(member=actor).values_list("through", flat=True).first() or 0
        path["member"] = actor.username
        path["viewerKey"] = viewer_key(actor)
    if context:
        path["milestones"] = context
    if len(recent) == HISTORY_LIMIT:
        earlier = activity.filter(pk__lt=recent[-1].pk).order_by("pk").values_list(
            "pk", "brick_id", "actor__username", "text", "created")
        path["past"] = [{"id":pk, "task":task, "actor":actor, "action":action, "at":at.isoformat()}
                        for pk,task,actor,action,at in earlier]
    return rows, {**path, "revision": revision(), "goals": goals, "goal": goal, "focus": focus or goal,
                  "tasks": tasks, "history": history, "findings": result_previews(task_ids, recent),
                  "counts": counts, "total": sum(counts.values())}
