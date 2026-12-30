"""First-pick trials over eligible title, model and prior-use evidence."""

from collections import defaultdict
from typing import NamedTuple
from . import robust
from .robust_common import rank as previous
from .history_common import words


# Small, editable feature vocabulary. No task IDs, request templates or project data.
_GROUPS = (
    "branch branches branching fork forks forked alternative alternatives variant variants version versions approach approaches",
    "orbit orbits orbital ring rings",
    "3d dimension dimensions dimensional depth",
    "feed feeds timeline timelines event events activity updates",
    "file files attachment attachments upload uploads attach",
    "image images photo photos picture pictures screenshot screenshots",
    "bug bugs defect defects issue issues problem problems",
    "delete deletes deletion remove removed removing",
    "edit edits editing modify modified",
    "owner owners assignee assignees assigned assignment assign",
    "vote voting votes ballot poll",
    "permission permissions access authorization",
    "layout layouts arrangement positioning",
    "compare comparison comparing evaluate",
    "notification notifications alert alerts",
    "search searching lookup find retrieve",
    "theme themes appearance styling",
    "export exports download downloads",
    "navigation navigate navigating",
    "comment comments discussion discussions",
)
_TOPICS = {w: group.split()[0] for group in _GROUPS for w in group.split()}


class Nomination(NamedTuple):
    task: int
    reason: str
    topic: str = ""


def topics(title):
    return {_TOPICS[w] for w in words(title) if w in _TOPICS}


def topic_match(query, pool, titles, uses):
    """Vote once per shared topic per distinct title, including previous uses."""
    wanted = topics(query)
    if not wanted:
        return None
    best = None
    winner = None
    for i in pool:
        direct = wanted & topics(titles[i])
        matches = direct.copy()
        votes = len(direct)
        related = uses.get(i, ())
        for j in related:
            overlap = wanted & topics(titles[j])
            votes += len(overlap)
            matches.update(overlap)
        score = (votes, len(direct), len(related), i)
        if votes and (best is None or score > best):
            best = score
            reason = "Related title" if direct else "Used for related work"
            winner = Nomination(i, reason, ", ".join(sorted(matches)))
    return winner


def graph_priorities(pool, lists, uses):
    """Prefer recent work supported by the graph and model, then repeated use."""
    newest = max(pool)
    if newest in lists["C"][:3] and newest in lists["B"]:
        yield Nomination(newest, "Recent work backed by Qwen")
    if uses:
        leader = max(uses, key=lambda i: (len(uses[i]), max(uses[i]), i))
        yield Nomination(leader, "Most reused solution")


def independent(lists, uses):
    c = lists["C"]
    if len(c) > 2 and c[1] in uses.get(c[0], ()) and c[2] not in uses.get(c[0], ()):
        return Nomination(c[2], "Alternative to a follow-up")


def rank(query, pool, titles, links, kind, lists, policy):
    base = previous(query, pool, titles, links, kind, lists, robust.choose)
    if (
        not base
        or kind != "solution"
        or not lists.get("C")
        or any(p["strong"] for p in base)
    ):
        return base
    allowed = set(pool)
    uses = defaultdict(set)
    for s, t in links:
        if s in allowed and t in titles and s != t:
            uses[s].add(t)
    old = {r["id"]: r for r in base}
    picks = {}
    for choice in policy(query, allowed, titles, uses, lists, old):
        if not choice:
            continue
        i = choice.task
        if i not in allowed:
            raise ValueError("Ineligible history suggestion")
        if i in picks:
            continue
        signals = {
            key: group.index(i) + 1 for key, group in lists.items() if i in group
        }
        if choice.topic:
            signals["topic"] = choice.topic
        picks[i] = dict(id=i, reason=choice.reason, strong=False, signals=signals)
        if len(picks) == 3:
            break
    for i, row in old.items():
        if len(picks) == 3:
            break
        picks.setdefault(i, row)
    return [
        dict(row, signals={**row["signals"], "uses": len(uses[i])})
        if i in uses
        else row
        for i, row in picks.items()
    ]
