"""Stateless drafts and an explicit, version-bound publication step."""

from django.contrib.auth.decorators import login_required
from django.core import signing
from django.db import transaction
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from . import work, connections
from .models import Brick, HistoryDecision
from .history_review import Catalog, remember, model_configured
from .structured_graph.planning import draft, conflicts
from .workspace import build_id

SALT = "spark.project-plan.20"
EXAMPLE = (
    "We want a reading list that remembers the last page, works offline, "
    "uses book covers but never uploads files. Try three different layouts. "
    "Maybe add tags later."
)


def _target(actor, ident):
    work.member(actor)
    root = build_id()
    if (
        not root
        or ident is not None
        and (ident == root or ident not in work.scope_rows(root))
    ):
        raise Http404
    parent = Brick.objects.get(pk=ident or root)
    if not work.can_split(parent, actor):
        raise work.WorkError("You cannot split this task in its current state.", 403)
    return parent


def _unpack(data, actor, parent, stage):
    try:
        payload = signing.loads(data.get("ticket", ""), salt=SALT, max_age=3600)
    except signing.BadSignature:
        raise work.WorkError(
            "This preview expired or changed. Start a fresh draft.", 409
        )
    if (payload["stage"], payload["actor"], payload["parent"]) != (
        stage,
        actor.pk,
        parent.pk,
    ):
        raise work.WorkError(
            "Check this plan from the workspace where you drafted it.", 403
        )
    if payload["version"] != parent.version:
        raise work.WorkError(
            "The task changed. Check its current state and build a new draft.", 409
        )
    return payload


def _read_fields(data, plan, new_project):
    if new_project and not plan.get("single"):
        plan["name"] = " ".join(data.get("name", "").split())
    for i, task in enumerate(plan["tasks"]):
        task["included"] = data.get(f"include_{i}") == "yes"
        task["title"] = data.get(f"title_{i}", "").strip()
        task["criteria"] = data.get(f"criteria_{i}", "").strip().replace("\r\n", "\n")
        task["choice"] = data.get(f"choice_{i}", "" if task["strong"] else "new")


def _single(data, parent):
    title = work.text_value(data.get("piece_title"), "a task title", 160)
    criteria = data.get("piece_criteria", "").strip().replace("\r\n", "\n")
    owner = data.get("owner", "")
    person = work.selected_members([owner])[0] if owner else None
    project = data.get("project", "").strip() or None
    if "\n" in title or "\r" in title or "\x00" in title or "\x00" in criteria:
        raise work.WorkError("Use a single line of plain text for the task title.")
    if (
        project
        and not Brick.objects.filter(
            pk__in=work.scope_rows(parent.pk), project=project, archived_at=None
        ).exists()
    ):
        raise work.WorkError("Choose a current project.", 409)
    item = dict(
        title=title,
        criteria=criteria or "Show a working example and a repeatable check.",
        quote=title,
        optional=False,
        group=0,
        alternative=False,
    )
    return dict(
        single=True,
        owner=person.pk if person else None,
        assignee=person.username if person else "",
        name=project,
        issues=[],
        tasks=[item],
        rules=[],
    )


def _project_name(plan, parent):
    name = work.text_value(plan["name"], "a project name", 80)
    existing = Brick.objects.filter(
        pk__in=work.scope_rows(parent.pk), project__isnull=False
    )
    if name.casefold() == parent.title.casefold() or any(
        name.casefold() == label.casefold()
        for label in existing.values_list("project", flat=True).distinct()
    ):
        raise work.WorkError("This project name is in use. Choose a different name.")
    return name


def _publication(plan, parent, new_project):
    if plan["issues"]:
        raise work.WorkError("Resolve the brief before reviewing.")
    catalog = Catalog(parent)
    selected = [item for item in plan["tasks"] if item["included"]]
    for item in selected:
        catalog.choose(item)
    if HistoryDecision.objects.filter(
        receipt__in=[i["receipt"] for i in selected]
    ).exists():
        raise work.WorkError("This review was already confirmed.", 409)
    plan["permission"] = any(i["mode"] == "extend" for i in selected)
    plan["reuse_count"] = sum(i["mode"] == "reuse" for i in selected)
    destination = any(i["mode"] in ("new", "extend") for i in selected)
    if plan.get("single"):
        project = plan["name"]
        if (
            project
            and destination
            and not Brick.objects.filter(
                pk__in=work.scope_rows(parent.pk), project=project, archived_at=None
            ).exists()
        ):
            raise work.WorkError("This project changed. Check past work again.", 409)
        if (
            plan.get("owner")
            and work.selected_members([plan["owner"]])[0].username != plan["assignee"]
        ):
            raise work.WorkError("The chosen member changed.", 409)
    else:
        project = (
            _project_name(plan, parent)
            if new_project and destination
            else parent.project
        )
    rows = []
    selected_groups = {}
    seen = set()
    constraints = ""
    if plan["rules"]:
        constraints = "\n\nShared constraints\n" + "\n".join(
            "• " + rule for rule in plan["rules"]
        )
    for item in plan["tasks"]:
        group = item["group"]
        included = item["included"]
        if group and selected_groups.setdefault(group, included) != included:
            raise work.WorkError(
                "Keep the full comparison together or leave out all its tasks."
            )
        if not included:
            continue
        if item["mode"] == "reuse":
            continue
        title = work.text_value(item["title"], "a task title", 160)
        criteria = work.text_value(item["criteria"], "a completion check", 2000)
        if any(s.startswith("Based on task #") for s in criteria.splitlines()):
            raise work.WorkError(
                "Link an accepted solution from the workspace after creation."
            )
        if any(c in title + criteria for c in ("\x00", "\r")) or "\n" in title:
            raise work.WorkError(
                "Use a single line for the title and plain text for the check."
            )
        if len(criteria + constraints) > 2000:
            raise work.WorkError(
                "Shorten the completion check or shared constraints to fit 2,000 characters."
            )
        if title.casefold() in seen:
            raise work.WorkError("Give each selected task a distinct title.")
        seen.add(title.casefold())
        conflict = conflicts(title, plan["rules"])
        if conflict:
            raise work.WorkError(conflict)
        rows.append((title, criteria + constraints))
    minimum = 1 if parent.state == Brick.State.GROUP else 2
    if len(rows) < minimum and not (not rows and plan["reuse_count"]):
        raise work.WorkError(
            "Select at least one task."
            if minimum == 1
            else "Splitting a task requires two or more outcomes."
        )
    if len(rows) > 24:
        raise work.WorkError("Select at most 24 tasks.")
    return project, rows


@transaction.atomic
def _save(actor, ident, payload, permission=False):
    """Check permissions and versions again while holding Spark's writer lock."""
    parent = _target(actor, ident)
    plan = payload["plan"]
    project, pieces = _publication(plan, parent, ident is None)
    if parent.pk != payload["parent"]:
        raise work.WorkError("Workspace changed. Build the draft again.", 409)
    if plan["permission"] and not permission:
        raise work.WorkError("Confirm permission to use the selected results.", 403)
    owner = plan.get("owner")
    created = (
        work.split(
            actor,
            parent.pk,
            payload["version"],
            pieces,
            "balance" if owner else "open",
            [owner] if owner else [],
        ).new_tasks
        if pieces
        else []
    )
    anchors = {}
    selected = [item for item in plan["tasks"] if item["included"]]
    creating = [item for item in selected if item["mode"] != "reuse"]
    for child, item in zip(created, creating, strict=True):
        child.project = project
        if item["mode"] == "branch":
            origin = Brick.objects.get(pk=item["selected"]["id"])
            child.branch_of = origin
            child.project = origin.project
            work.record_alternative(origin, child, actor)
        elif item["alternative"]:
            origin = anchors[item["group"]]
            child.branch_of = origin
            work.record_alternative(origin, child, actor)
        elif item["group"] and not item.get("comparison"):
            anchors[item["group"]] = child
    Brick.objects.bulk_update(created, ["project", "branch_of"])
    for child, item in zip(created, creating, strict=True):
        if item["mode"] == "extend":
            connections.update(
                actor,
                child.pk,
                dict(
                    action="connect",
                    result=str(item["selected"]["result"]),
                    reason="Extend the accepted work with a new completion check.",
                    permission="yes" if permission else "no",
                ),
            )
        remember(item, child)
    for item in selected:
        if item["mode"] == "reuse":
            remember(item, None)
    return created[0].pk if created else selected[0]["selected"]["id"]


def _ticket(actor, parent, plan, stage):
    return signing.dumps(
        dict(
            stage=stage,
            actor=actor.pk,
            parent=parent.pk,
            version=parent.version,
            plan=plan,
        ),
        salt=SALT,
        compress=True,
    )


@login_required
@require_http_methods(["GET", "POST"])
def planner(request, ident=None):
    actor = request.user
    data = request.POST
    context = dict(
        stage="write", new_project=ident is None, model_available=model_configured()
    )
    status = 200
    try:
        parent = _target(actor, ident)
        context["parent"] = parent
        context["brief"] = (
            parent.criteria
            if ident
            else (EXAMPLE if request.GET.get("example") else "")
        )
        if request.method == "POST":
            action = data.get("action")
            if action == "draft" or (action == "single" and ident is None):
                source = data.get("brief", "").replace("\r\n", "\n").strip()
                if action == "single":
                    source = data.get("piece_title", "").strip()
                context["brief"] = source
                try:
                    plan = (
                        _single(data, parent) if action == "single" else draft(source)
                    )
                except ValueError as exc:
                    raise work.WorkError(str(exc)) from exc
                plan["source"] = source
                catalog = Catalog(parent)
                for item in plan["tasks"]:
                    item["included"] = not item["optional"]
                    catalog.suggest(item)
            elif action in ("review", "rewrite", "edit", "save", "rank", "refresh"):
                stage = "review" if action in ("save", "edit") else "edit"
                payload = _unpack(data, actor, parent, stage)
                plan = payload["plan"]
                context["brief"] = plan["source"]
                if action == "save":
                    fields = {
                        "action",
                        "confirm",
                        "ticket",
                        "csrfmiddlewaretoken",
                        "permission",
                    }
                    if (
                        data.getlist("confirm") != ["yes"]
                        or data.getlist("action") != ["save"]
                        or len(data.getlist("ticket")) != 1
                        or set(data) - fields
                    ):
                        raise work.WorkError(
                            "Confirm the reviewed plan before creating tasks."
                        )
                    first = _save(
                        actor, ident, payload, data.getlist("permission") == ["yes"]
                    )
                    return redirect(reverse("board") + f"?view=board&focus={first}")
                if action in ("review", "rank", "refresh"):
                    _read_fields(data, plan, ident is None)
                    if action in ("rank", "refresh"):
                        index = (
                            work.positive_id(request.GET.get("card", data.get("card")))
                            - 1
                        )
                        if index < 0 or index >= len(plan["tasks"]):
                            raise work.WorkError("Select an existing card.")
                        item = plan["tasks"][index]
                        work.text_value(item["title"], "a task title", 160)
                        method = Catalog(parent).suggest(
                            item, use_model=action == "rank"
                        )
                        if action == "rank" and method != "ABC":
                            context["notice"] = (
                                "Qwen could not rank these titles. Showing graph suggestions combined with title search."
                            )
                        else:
                            context["notice"] = (
                                f"Updated suggestions for task {index + 1}. Select how to proceed."
                            )
                        context["focus_card"] = index + 1
                    else:
                        catalog = None
                        for item in plan["tasks"]:
                            if item["included"] and item["title"] != item["query"]:
                                catalog = catalog or Catalog(parent)
                                linked = item["choice"] not in ("new", "")
                                catalog.suggest(item)
                                if linked or item["strong"]:
                                    action = "refresh"
                                    context["notice"] = (
                                        "The title changed. Check the refreshed suggestions before continuing."
                                    )
            else:
                raise work.WorkError("Choose a planning step.")
            if plan["issues"]:
                context["issues"] = plan["issues"]
            elif action != "rewrite":
                context.update(
                    plan=plan, stage="edit", ticket=_ticket(actor, parent, plan, "edit")
                )
                if action == "review":
                    project, pieces = _publication(plan, parent, ident is None)
                    context.update(
                        stage="review",
                        count=len(pieces),
                        project=project,
                        only_branches=bool(pieces)
                        and all(
                            t["mode"] in ("branch", "reuse")
                            for t in plan["tasks"]
                            if t["included"]
                        ),
                        ticket=_ticket(actor, parent, plan, "review"),
                    )
    except work.WorkError as exc:
        status = exc.status
        context["error"] = str(exc)
        if status == 403:
            context = {"stage": "denied", "error": str(exc)}
    return render(request, "planner.html", context, status=status)
