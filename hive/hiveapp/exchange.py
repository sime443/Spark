"""A hand-carried problem and a proposed answer. No remote authority or transport.

The digest binds the fields a person previewed. Sender identity is unverified.
Receipts store local links and a digest, never an extra copy of the task text.
"""
import hashlib
import json
import re
from dataclasses import dataclass
from uuid import UUID

from django.db import IntegrityError, transaction
from django.utils.crypto import salted_hmac

from . import work
from .agent_work import require_human
from .models import Brick, ExchangeReceipt, Finding
from .work import WorkError
from .workspace import build_id


FORMAT = "spark.exchange.v1"
MAX_BYTES = 65536
_COMMON = {"format", "id", "type", "credit"}
_FIELDS = {
    "problem": _COMMON | {"title", "criteria"},
    "proposal": _COMMON | {"problem_id", "problem_digest", "kind", "summary", "evidence"},
}
_LIMITS = {"credit": 80, "title": 160, "criteria": 2000, "summary": 4000, "evidence": 4000}
_CONTROLS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\ud800-\udfff\u202a-\u202e\u2066-\u2069]")
# Catch common accidental pastes. Only a person can decide whether free text is safe to share.
_SECRET = re.compile(
    r"""(?ix)
    (?:\b|_)(?:password\d*|passwd|api[_\ -]?key|(?:access|refresh|auth)[_\ -]?token
        |client[_\ -]?secret|secret(?:[_\ -]?key)?|token|agent_(?:local|remote)_key|invitation[_\ -]?code)
        ['"]?\s*[:=]\s*['"]?[^\s'"]+
    | \bbearer\s+[a-z0-9._~+/-]{8,}
    | \bauthorization:\s*(?:basic|token)\s+\S+
    | \bsk-(?:proj-)?[a-z0-9_-]{20,}
    | ://[^/\s@:]+:[^/\s@]+@
    | -----BEGIN\ [A-Z0-9\ ]*PRIVATE\ KEY-----
    """
)


def encode(packet):
    """Canonical representation for both local comparisons and the download."""
    return json.dumps(packet, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _digest(packet):
    return hashlib.sha256(encode(packet)).hexdigest()


def _confirm(packet, digest):
    if digest != _digest(packet):
        raise WorkError("The packet changed. Preview the exact contents again.", 409)


def _fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise WorkError("Use each field only once.")
    return fields


def _validate(packet):
    if (not isinstance(packet, dict) or not all(isinstance(value, str) for value in packet.values())
            or packet.get("format") != FORMAT or set(packet) != _FIELDS.get(packet.get("type"))):
        raise WorkError("Choose one Spark problem or proposal with exactly the supported fields.")
    for key in ("id", "problem_id"):
        if key in packet:
            try:
                ident = UUID(packet[key])
            except ValueError:
                raise WorkError("Invalid packet identifier.") from None
            if str(ident) != packet[key] or ident.version != 4:
                raise WorkError("Invalid packet identifier.")
    if packet["type"] == "proposal":
        if (packet["id"] == packet["problem_id"] or not re.fullmatch("[0-9a-f]{64}", packet["problem_digest"])
                or packet["kind"] not in Finding.Kind.values):
            raise WorkError("Check the original problem reference and result type.")
    for field, limit in _LIMITS.items():
        if field not in packet:
            continue
        value = packet[field]
        if not 1 <= len(value) <= limit or value != value.strip():
            raise WorkError(f"Use 1–{limit} characters for {field}, without surrounding spaces.")
        if _CONTROLS.search(value) or (field in ("title", "credit") and not value.isprintable()):
            raise WorkError("Use plain text and keep the title and credit on one line.")
        if _SECRET.search(value):
            raise WorkError("This looks like a credential. Use a copy with private information removed.")
        if any(line.startswith("Based on task #") for line in value.splitlines()):
            raise WorkError("Leave out local task references. They only apply inside their original workspace.")
    return packet


def _parse(raw):
    if not isinstance(raw, (bytes, str)) or len(raw) > MAX_BYTES:
        raise WorkError("Use a UTF-8 Spark JSON packet up to 64 KiB.")
    try:
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8")
        elif len(raw.encode("utf-8")) > MAX_BYTES:
            raise WorkError("Use a UTF-8 Spark JSON packet up to 64 KiB.")
        return _validate(json.loads(raw, object_pairs_hook=_fields))
    except (ValueError, RecursionError):
        raise WorkError("Use a valid UTF-8 Spark JSON packet.") from None


def _local_id(ident):
    ident = work.positive_id(ident)
    root = build_id()
    if not root or ident not in work.scope_rows(root):
        raise WorkError("This task is unavailable.", 404)
    return ident


def _held(task, actor):
    if task.assignee_id != actor.pk:
        raise WorkError("Only the person holding this task can exchange its problem.", 403)
    if task.state != Brick.State.WORKING:
        raise WorkError("Choose a task in progress.", 409)


def _packet_id(actor, task, finding):
    # A stable opaque UUID lets the preview run without saving a draft. Always
    # reuse a committed UUID after a restore, even if the signing key rotated.
    source = f"proposal:{finding.pk}" if finding else f"problem:{task.version}"
    local = f"{actor.pk}:{actor.date_joined.isoformat()}:{task.pk}:{source}"
    opaque = salted_hmac(FORMAT, local, algorithm="sha256").digest()[:16]
    return str(UUID(bytes=opaque, version=4))


def _problem(task, packet_id, credit):
    return dict(format=FORMAT, type="problem", id=str(packet_id), credit=credit,
                title=task.title, criteria=task.criteria)


def _check_source(task, problem):
    if _digest(_problem(task, problem.packet_id, problem.credit)) != problem.digest:
        raise WorkError("This task no longer matches the original problem.", 409)


@dataclass(frozen=True)
class _Transfer:
    packet: dict
    task: Brick
    problem: ExchangeReceipt | None = None
    finding: Finding | None = None
    previous: ExchangeReceipt | None = None

    def preview(self):
        return {"packet": self.packet, "digest": _digest(self.packet)}


def _outgoing(actor, ident, version, credit):
    require_human(actor)
    task = work.current(actor, _local_id(ident), version)
    if not isinstance(credit, str):
        raise WorkError("Choose how to credit this work.")
    receipts = task.exchange_receipts
    problem = receipts.filter(type="problem", direction="received").first()
    finding = None
    if problem:
        # A received request cannot be forwarded as a locally authored problem.
        _check_source(task, problem)
        decision = {Brick.State.REVIEW: Finding.Decision.PENDING, Brick.State.DONE: Finding.Decision.ACCEPTED}
        if task.state not in decision:
            raise WorkError("Submit a result for this imported problem before returning a proposal.", 409)
        finding = task.findings.filter(decision=decision[task.state]).order_by("-pk").first()
        if not finding or finding.author_id != actor.pk or task.assignee_id != actor.pk:
            raise WorkError("Only the author of the current result can return it.", 403)
        previous = receipts.filter(direction="sent", problem=problem, finding=finding).first()
    else:
        _held(task, actor)
        previous = receipts.filter(direction="sent", type="problem", version=task.version).first()
    if previous and (previous.actor_id != actor.pk or previous.credit != credit):
        raise WorkError("This packet was already sent. Use its original credit to download it again.", 409)
    packet_id = str(previous.packet_id) if previous else _packet_id(actor, task, finding)
    if finding:
        packet = dict(format=FORMAT, type="proposal", id=packet_id, credit=credit,
                      problem_id=str(problem.packet_id), problem_digest=problem.digest,
                      kind=finding.kind, summary=finding.summary, evidence=finding.evidence)
    else:
        packet = _problem(task, packet_id, credit)
    _validate(packet)
    if previous:
        _confirm(packet, previous.digest)
    return _Transfer(packet, task, problem, finding, previous)


def _record(actor, direction, packet, task, problem=None, finding=None):
    try:
        ExchangeReceipt.objects.create(
            actor=actor, direction=direction, type=packet["type"], packet_id=UUID(packet["id"]),
            digest=_digest(packet), credit=packet["credit"], brick=task, version=task.version,
            problem=problem, finding=finding,
        )
    except IntegrityError:
        raise WorkError("This packet has already been exchanged.", 409) from None
    description = (f"prepared a {packet['type']} for hand delivery" if direction == "sent"
                   else f"imported an unverified {packet['type']}")
    work.record(task, actor, description, work.task_stage(task))


@transaction.atomic
def prepare(actor, ident, version, credit):
    return _outgoing(actor, ident, version, credit).preview()


@transaction.atomic
def send(actor, ident, version, credit, digest):
    outgoing = _outgoing(actor, ident, version, credit)
    _confirm(outgoing.packet, digest)
    if not outgoing.previous:
        _record(actor, "sent", outgoing.packet, outgoing.task, outgoing.problem, outgoing.finding)
    return outgoing.packet


def _incoming(actor, raw):
    require_human(actor)
    packet = _parse(raw)
    if ExchangeReceipt.objects.filter(packet_id=packet["id"]).exists():
        raise WorkError("This Spark already sent or received that packet.", 409)
    if packet["type"] == "problem":
        root = Brick.objects.select_for_update().filter(pk=build_id(), state=Brick.State.GROUP, archived_at=None).first()
        if not root:
            raise WorkError("This workspace is unavailable.", 404)
        return _Transfer(packet, root)
    problem = ExchangeReceipt.objects.filter(
        direction="sent", type="problem", packet_id=packet["problem_id"], digest=packet["problem_digest"],
    ).first()
    if not problem:
        raise WorkError("This proposal does not match a problem sent by this Spark.", 409)
    if problem.actor_id != actor.pk:
        raise WorkError("Only the person who sent this problem can import its proposal.", 403)
    task = work.current(actor, _local_id(problem.brick_id), problem.version)
    _held(task, actor)
    _check_source(task, problem)
    return _Transfer(packet, task, problem)


@transaction.atomic
def preview(actor, raw):
    incoming = _incoming(actor, raw)
    result = incoming.preview()
    if incoming.problem:
        result["target"] = {"id": incoming.task.pk, "title": incoming.task.title}
    return result


@transaction.atomic
def receive(actor, raw, digest):
    incoming = _incoming(actor, raw)
    packet, task = incoming.packet, incoming.task
    _confirm(packet, digest)
    finding = None
    if incoming.problem:
        # The local carrier takes responsibility. Unverified credit is stored
        # separately and never used to look up, create or impersonate a member.
        finding = work.submit(actor, task.pk, task.version,
                              {key: packet[key] for key in ("kind", "summary", "evidence")})
        task = finding.brick
    else:
        root = work.split(actor, task.pk, task.version, [(packet["title"], packet["criteria"])], "open", [])
        task, = root.new_tasks
    _record(actor, "received", packet, task, incoming.problem, finding)
    return task


def history(actor, ident):
    require_human(actor)
    receipts = ExchangeReceipt.objects.filter(brick_id=_local_id(ident)).select_related("problem").order_by("-pk")
    return [
        dict(id=str(row.packet_id), type=row.type, direction=row.direction, credit=row.credit,
             digest=row.digest, problem_id=str(row.problem.packet_id) if row.problem_id else None,
             created=row.created.isoformat(), version=row.version, finding_id=row.finding_id)
        for row in receipts
    ]
