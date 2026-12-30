"""On-demand retrieval over a fresh, permission-filtered snapshot of this installation."""
from datetime import datetime, timezone
import re
from unicodedata import normalize

from django.db import transaction
from django.db.models import Min

from . import recall_local
from .agent_work import PUBLIC
from .models import Activity, AgentRun, Brick, Finding, ExchangeReceipt
from .memory import visible_notes, workspace_ids
from .recall_engine import _tokens
from .recall_policy import Recall, RankingError

WINDOW = 400
REFERENCE = re.compile(r"(?i)(?:#\s*|\b(task|note|proposal|finding|comment|message)\s*#?\s*)([1-9]\d{0,17})\b")


@transaction.atomic
def snapshot(actor, include_private, references=()):
    """No global index. Authorize before selecting any text or following a reference."""
    scope = workspace_ids()
    live = Brick.objects.filter(pk__in=scope, archived_at=None)
    scope = list(live.values_list("pk", flat=True))
    records = []
    clipped = []
    earliest = datetime.min.replace(tzinfo=timezone.utc)

    def limited(label, rows):
        # Always extend the already authorized queryset. Never look up an object
        # by a supplied id before applying this actor's visibility filters.
        extra = {pk for kind, pk in references if label == kind + "s"}
        for i, row in enumerate(rows[:WINDOW + 1]):
            if i == WINDOW:
                clipped.append(label)
                break
            extra.discard(row.pk)
            yield row
        if extra:
            yield from rows.filter(pk__in=extra)

    def add(kind, pk, task, body, date, author, label, parent=None, private=False, counter=False, receipt=None):
        origin = None
        if receipt and receipt.direction == "received":
            origin = {"id": str(receipt.packet_id), "credit": receipt.credit, "verified": False}
            label += " · Outside credit (unverified) · " + receipt.credit
        records.append(dict(kind=kind, id=pk, task=task.pk if task else None,
                            title=task.title if task else "", body=body, at=date,
                            author=author, label=label, parent=parent, private=private, counter=counter, origin=origin))

    notes = visible_notes(actor, scope)
    if not include_private:
        notes = notes.filter(shared__isnull=False)
    for entry in limited("notes", notes.order_by("-updated", "-pk")):
        add("note", entry.pk, entry.task, entry.body, entry.shared or entry.updated,
            entry.author.username, "Shared note" if entry.shared else "Your private note",
            parent=("note", entry.reply_to_id) if entry.reply_to_id and entry.shared else None,
            private=not entry.shared)
    # Keep local accountability distinct from the external credit. A returned
    # suggestion remains unverified even when a local member imported it.
    origins = {row.brick_id: row for row in ExchangeReceipt.objects.filter(
        direction="received", type="problem", brick_id__in=scope)}

    tasks = live.exclude(parent=None).select_related("creator").annotate(start=Min("activity__created"))
    for task in limited("tasks", tasks.order_by("-pk")):
        add("task", task.pk, task, task.title + "\n" + task.criteria, task.start,
            task.creator.username if task.creator_id else "", task.get_state_display(), receipt=origins.get(task.pk))
    findings = Finding.objects.filter(brick_id__in=scope).select_related(
        "brick", "author", "reviewer", "exchange_receipt")
    for result in limited("findings", findings.order_by("-pk")):
        body = result.summary + "\n" + result.evidence
        if result.reviewed and result.note and result.reviewer:
            body += "\nReviewed by " + result.reviewer.username + " · " + result.note
        add("finding", result.pk, result.brick, body, result.reviewed or result.created,
            result.author.username, result.get_kind_display() + " · " + result.get_decision_display(),
            counter=result.kind in ("dead_end", "counterexample") or result.decision == "changes",
            receipt=getattr(result, "exchange_receipt", None))
    comments = Activity.objects.filter(brick_id__in=scope, transition__kind="comment").select_related(
        "brick", "actor")
    for event in limited("comments", comments.order_by("-pk")):
        referred = event.transition.get("replyTo")
        add("comment", event.pk, event.brick if event.brick.parent_id else None,
            event.transition.get("message", "") or event.text, event.created, event.actor.username,
            "Task discussion" if event.brick.parent_id else "Colab",
            parent=("comment", referred) if referred else None)
    # Only published text belongs in this search. Never load a prompt, context or a draft.
    proposals = AgentRun.objects.filter(task_id__in=scope, shared__isnull=False, status__in=PUBLIC
        ).select_related("agent", "agent__sponsor", "task", "requester").defer("prompt", "context")
    for run in limited("proposals", proposals.order_by("-shared", "-pk")):
        body = run.reply
        if run.note and run.decided:
            body += "\nDecision by " + run.requester.username + " · " + run.note
        add("proposal", run.pk, run.task, body, run.decided or run.shared,
            run.agent.name + " via " + run.agent.sponsor.username,
            "AI proposal · " + run.get_status_display(), counter=run.status == "declined")
    records.sort(key=lambda r: (r["at"] or earliest, r["id"]))
    return records, clipped


def excerpt(text, terms):
    if len(text) <= 460:
        return text
    folded = text.casefold()
    anchor = min((pos for term in terms if (pos := folded.find(term)) != -1), default=0)
    start = min(len(text) - 460, max(0, anchor - 95))
    return ("…" if start else "") + text[start:start+460] + ("…" if start + 460 < len(text) else "")


def requested_sources(query):
    reference = normalize("NFKC", query).strip()
    if re.fullmatch(r"[1-9]\d{0,17}", reference):
        reference = "#" + reference
    requested = []
    for kind, pk in REFERENCE.findall(reference):
        kind = kind.casefold() or "task"
        ref = ("comment" if kind == "message" else kind, int(pk))
        if ref not in requested:
            requested.append(ref)
        if len(requested) == 5:
            break
    exact = bool(requested) and not REFERENCE.sub("", reference).strip(" \t\r\n,;")
    return requested, exact


def retrieve(actor, query, include_private=False):
    references, exact = requested_sources(query)
    items, clipped = snapshot(actor, include_private, references)
    rankers = {"graph": recall_local.GRAPH, "chimera": recall_local.CHIMERA}
    index = Recall(**rankers)
    ids = {(r["kind"], r["id"]): i for i, r in enumerate(items, 1)}
    for i, r in enumerate(items, 1):
        # Only a persisted, shared reply to a prior visible source is a training pair.
        # A mention, a task assignment and a like are never evidence of a reply.
        parent = ids.get(r["parent"])
        index.add(r["body"], parent if parent and parent < i else None)

    fallback = []

    def ranked(desk):
        if exact:
            return ()
        try:
            return index.rank(desk, query)
        except RankingError as error:
            fallback.append(desk)
            return error.baseline

    def replaced(desk):
        return not exact and rankers[desk] is not None and desk not in fallback

    terms = set(_tokens(query))
    explicit = [ids[ref] for ref in references if ref in ids]
    hits = list(dict.fromkeys([*explicit, *ranked("graph")]))
    # Exact substring recovery for identifiers, short words and scripts without word breaks.
    if not hits and not references and not replaced("graph"):
        needle = query.casefold()
        hits = [i for i in range(len(items), 0, -1) if needle in items[i - 1]["body"].casefold()]
    hits = hits[:5]
    related = ranked("chimera") if hits else ()

    def card(i, reason):
        r = items[i-1]
        return {**{k: r[k] for k in ("kind", "id", "task", "title", "author", "label", "private")},
                "body": excerpt(r["body"], terms or {query.casefold()}), "at": r["at"].isoformat() if r["at"] else None,
                "why": reason, "origin": r.get("origin")}

    def explanation(i):
        if i in explicit:
            return "Direct reference"
        if replaced("graph"):
            return "Selected by the local Graph ranker"
        common = terms & set(_tokens(items[i-1]["body"]))
        return "Matches " + ", ".join(sorted(common)[:5]) if common else "Exact text"

    alternatives = {}
    seen = {items[i-1]["body"].strip().casefold() for i in hits}

    def suggest(i, reason):
        if not i or i in hits or i in alternatives or len(alternatives) >= 3:
            return
        text = items[i-1]["body"].strip().casefold()
        if text in seen:
            return
        alternatives[i] = card(i, reason)
        seen.add(text)

    if replaced("chimera"):
        for i in related:
            suggest(i, "Selected by the local Chimera ranker")
    else:
        topics = {items[i-1]["task"] for i in hits if items[i-1]["task"]}
        # A recorded objection or dead end can be more useful than another similar text.
        for i in range(len(items), 0, -1):
            r = items[i-1]
            if r["counter"] and r["task"] in topics:
                suggest(i, "A setback on the same task. Do the earlier conditions still apply?")
                if alternatives:
                    break
        for i in hits:
            kind = "message" if items[i-1]["kind"] == "comment" else "note"
            suggest(ids.get(items[i-1]["parent"]), f"The {kind} this reply addressed")
        for i in range(len(items), 0, -1):
            if ids.get(items[i-1]["parent"]) in hits:
                kind = "message" if items[i-1]["kind"] == "comment" else "note"
                suggest(i, f"Someone replied to this {kind}. Did that change the conclusion?")
        for i in related:
            if terms & set(_tokens(items[i-1]["body"])):
                suggest(i, "A different match to the same words. Compare the circumstances.")
        for i in range(len(items), 0, -1):
            r = items[i-1]
            if r["task"] in topics and r["kind"] in ("note", "finding", "proposal", "comment"):
                suggest(i, "From the same task. Could this change your interpretation?")
    result = dict(graph=[card(i, explanation(i)) for i in hits], chimera=list(alternatives.values()),
                  searched=len(items), clipped=clipped, window=WINDOW, replies=index.replies)
    if fallback:
        result["fallback"] = fallback
    return result
