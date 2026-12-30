"""Deterministic, side-effect-free project drafting over the Structured Graphing DAG.

Clauses supply evidence for editable suggestions. A draft grants no authority
to publish tasks. The caller must validate the exact selection on review.
"""

import re
from textwrap import shorten

from .engine import Graph, Step

LIMIT = 24
MAX_SOURCE = 4000
_BULLET = re.compile(r"^(?:(?:[-*+•]|\d+[.)])\s+)?(?:\[([ xX])\]\s*)?")
_GOAL = re.compile(r"^(?:i|we) (?:want|need|would like) (?:an? |the )?", re.I)
_ACTIONS = (
    r"add|build|create|design|develop|write|ship|make|test|check|record|measure|"
    r"support|save|export|import|implement|compare|try|verify|use|uses|remember|"
    r"remembers|allow|prepare|run|publish|update|include|enable|show|connect|track"
)
_DIVIDE = re.compile(
    r"(?:,\s*(?:(?:and|but)\s+)?|\s+(?:then|and then|and|but)\s+)"
    rf"(?=(?:{_ACTIONS}|(?:it )?must|works? offline|doesn['’]t|does not|"
    r"do not|don['’]t|never|avoid|keep|maybe|optional|later)\b)",
    re.I,
)
_LATER = re.compile(
    r"^(?:maybe|perhaps|optionally|optional|later|eventually|nice to have)\b[ :,-]*",
    re.I,
)
_NEG = re.compile(
    r"^(?:please )?(?:(?:it|this|we|you|the app|the system) )?"
    r"(?:never|do not|don't|does not|doesn't|must not|mustn't|cannot|"
    r"can't|no|avoid|without|exclude|skip|leave out)\b[ :,-]*",
    re.I,
)
_RULE = re.compile(r"^(?:constraints?|requirements?|limits?|rules?)\s*:\s*", re.I)
_BOUND = re.compile(
    r"^(?:(?:it|this|the app|the system) )?(?:must|shall|needs? to|"
    r"has to|requires?|works? offline|runs? offline|offline only|"
    r"keep .{1,100} (?:under|below|above|within|at most)|at most|at least)\b",
    re.I,
)
_TRY = re.compile(
    r"^(?:try|compare|explore|prototype|test(?= .*\b(?:approaches|alternatives|layouts|variants|strategies|designs)\b))\s+"
    r"(\d+|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)"
    r"\s+(?:different\s+)?(.+)$",
    re.I,
)
_NUMBERS = "zero one two three four five six seven eight nine ten eleven twelve".split()
_VERBS = {
    "uses": "Use",
    "remembers": "Remember",
    "supports": "Support",
    "saves": "Save",
    "includes": "Include",
    "allows": "Allow",
    "shows": "Show",
    "tracks": "Track",
}


def _clean(text):
    return " ".join(text.replace("’", "'").split()).strip(" .;!,")


def _title(text):
    text = re.sub(r"^(?:please |then )", "", text, flags=re.I)
    verb, _, tail = text.partition(" ")
    text = _VERBS.get(verb.lower(), verb) + (" " + tail if tail else "")
    return text[:1].upper() + text[1:]


def _fragments(source):
    parts = []
    shared = False
    for line in source.splitlines():
        line = line.strip()
        # A previous Spark task can itself be the brief for a smaller split.
        if line == "Shared constraints":
            shared = True
            continue
        if shared and line.startswith("• "):
            parts.append(dict(quote=line[2:].strip(), shared=True))
            continue
        shared = False
        bullet = _BULLET.match(line)
        if bullet.group(1) in ("x", "X"):
            continue
        line = line[bullet.end() :].strip()
        if not line:
            continue
        if "|" in line:
            parts.append(dict(quote=line, checklist=True))
            continue
        for sentence in re.split(r"(?<=[.!?])\s+|;\s*", line):
            if not sentence.strip():
                continue
            relative = re.search(r"\s+that\s+", sentence, re.I)
            if _GOAL.match(sentence) and relative:
                parts.append(dict(quote=sentence[: relative.start()], goal=True))
                sentence = sentence[relative.end() :]
            if ":" in sentence and _TRY.fullmatch(_clean(sentence)):
                parts.append(dict(quote=sentence))
                continue
            # Keep negated and optional lists together, including coordinated verbs.
            start = 0
            for boundary in _DIVIDE.finditer(sentence):
                part = sentence[start : boundary.start()].strip()
                normalized = _clean(part)
                if (
                    _NEG.match(normalized)
                    or _LATER.match(normalized)
                    or _RULE.match(normalized)
                ):
                    break
                if part:
                    parts.append(dict(quote=part))
                start = boundary.end()
            if sentence[start:].strip():
                parts.append(dict(quote=sentence[start:].strip()))
    return parts


def _classify(parts):
    items = []
    for fragment in parts:
        raw = fragment["quote"]
        text = _clean(raw)
        if not text:
            continue
        if fragment.get("shared"):
            items.append(dict(quote=raw, kind="rule", text=raw))
            continue
        if fragment.get("goal"):
            items.append(dict(quote=raw, kind="goal", text=_GOAL.sub("", text)))
            continue
        # A sentence describing existing work is context for review, not another request.
        if not fragment.get("checklist") and re.match(
            r"^(?:this is (?:a )?(?:test|check) (?:as|because) )?(?:(?:we|i|you) (?:already|allready) (?:have|built|implemented)|(?:it|this) (?:already|allready) exists)\b",
            text,
            re.I,
        ):
            continue
        if fragment.get("checklist"):
            title, _, done = raw.partition("|")
            label = _clean(title)
            if _NEG.match(label) or _RULE.match(label):
                items.append(dict(quote=raw, kind="rule", text=text))
                continue
            optional = bool(_LATER.match(label))
            items.append(
                dict(
                    quote=raw,
                    kind="optional" if optional else "check",
                    text=_LATER.sub("", title.strip()),
                    done=done.strip(),
                )
            )
            continue
        if _NEG.match(text) or _RULE.match(text) or _BOUND.match(text):
            items.append(dict(quote=raw, kind="rule", text=_RULE.sub("", text)))
            continue
        optional = bool(_LATER.match(text) or re.search(r"\s+later$", text, re.I))
        text = re.sub(r"\s+later$", "", _LATER.sub("", text), flags=re.I)
        if _NEG.match(text):
            items.append(dict(quote=raw, kind="rule", text=text))
            continue
        if _GOAL.match(text):
            text = "Build " + _GOAL.sub("", text)
        items.append(
            dict(quote=raw, kind="optional" if optional else "task", text=text)
        )
    return items


def _subject(text):
    text = _clean(text).casefold()
    text = re.sub(
        r"^(?:please )?(?:add|build|make|include|enable|support|implement|use|allow|create)\s+",
        "",
        text,
    )
    return re.sub(r"^(?:a|an|the)\s+", "", text)


def conflicts(title, rules):
    """Recognize direct collisions. A reviewer still checks broader requirements."""
    for rule in rules:
        match = _NEG.match(rule)
        if match:
            denied = _subject(rule[match.end() :])
            if denied and any(_subject(part) == denied for part in title.split(" · ")):
                return f"“{title}” conflicts with “{rule}”. Revise the brief."
    return ""


def _checks(text):
    if re.match(r"^remember\b", text, re.I):
        return f"{text}. Reopen a test conversation and show which details survived."
    if re.search(r"\bGPU\b", text, re.I):
        return f"{text}. Record the device, peak memory and utilization during a repeatable workload."
    if re.match(r"^export\b", text, re.I):
        return (
            f"{text}. Open a sample export and compare its contents with the original."
        )
    if re.match(r"^(?:test|check|verify|measure|compare)\b", text, re.I):
        return f"{text}. Record the setup, result and a repeatable check."
    return f"{text}. Show a working example and how another member can verify it."


def _tasks(items):
    tasks, issues = [], []
    seen = set()
    for item in items:
        if item["kind"] in ("goal", "rule"):
            continue
        text = _title(item["text"])
        optional = item["kind"] == "optional"
        if not text or ("done" in item and not item["done"]):
            issues.append(
                "Give each task a title and each checklist entry a completion check."
            )
            continue
        key = (text.casefold(), item.get("done", ""), optional)
        if key in seen:
            continue
        seen.add(key)
        trial = _TRY.fullmatch(text) if item["kind"] == "task" else None
        if trial:
            token, subject = trial.groups()
            count = int(token) if token.isdigit() else _NUMBERS.index(token.lower())
            if not 2 <= count <= 12:
                issues.append(
                    "Use 2 to 12 alternatives per comparison or split the brief."
                )
                continue
            subject, separator, choices = subject.partition(":")
            subject = subject.strip()
            labels = []
            if separator:
                labels = [
                    part.strip()
                    for part in re.split(
                        r",\s*(?:and\s+)?|\s+and\s+", choices.strip(), flags=re.I
                    )
                ]
                if (
                    not subject
                    or len(labels) != count
                    or len({label.casefold() for label in labels}) != count
                    or any(
                        not label or _NEG.match(label) or _LATER.match(label)
                        for label in labels
                    )
                ):
                    issues.append(
                        f"List {count} distinct options for this comparison. Put constraints and optional tasks in separate sentences."
                    )
                    continue
            name = _title(subject)
            group = len(tasks) + 1
            for i in range(count):
                label = labels[i] if labels else chr(65 + i)
                approach = label if labels else f"approach {label}"
                tasks.append(
                    dict(
                        title=f"{name} · {label}",
                        criteria=f"Try {approach} for {subject}. Describe the method and record results on the shared example.",
                        quote=item["quote"],
                        optional=False,
                        group=group,
                        alternative=i > 0,
                    )
                )
            options = ", ".join(labels) if labels else f"all {count} approaches"
            tasks.append(
                dict(
                    title=f"Compare {subject}",
                    criteria=f"Compare {options} on the same example. Report trade-offs and justify a recommendation.",
                    quote=item["quote"],
                    optional=False,
                    group=group,
                    alternative=False,
                    comparison=True,
                )
            )
        else:
            tasks.append(
                dict(
                    title=text,
                    criteria=item.get("done") or _checks(text),
                    quote=item["quote"],
                    optional=optional,
                    group=0,
                    alternative=False,
                )
            )
        if len(tasks) > LIMIT:
            issues.append(f"Split the brief into batches of at most {LIMIT} tasks.")
            break
    return dict(tasks=tasks, issues=issues)


def _assemble(items, proposed):
    rules = list(dict.fromkeys(i["text"] for i in items if i["kind"] == "rule"))
    tasks, issues = proposed["tasks"], proposed["issues"].copy()
    if not tasks and not issues:
        issues.append(
            "Add a concrete outcome to the brief. Rules alone cannot create a task."
        )
    for task in tasks:
        if len(task["title"]) > 160 or len(task["criteria"]) > 2000:
            issues.append(
                "Shorten the task to 160 characters and the completion check to 2,000."
            )
        collision = conflicts(task["title"], rules)
        if collision:
            issues.append(collision)
    goal = next((i["text"] for i in items if i["kind"] == "goal"), "")
    if not goal and tasks:
        goal = re.sub(
            r"^(?:build|make|create|design|develop)\s+(?:an? |the )?",
            "",
            tasks[0]["title"],
            flags=re.I,
        ).split(" · ")[0]
    return dict(
        name=shorten(_title(goal), width=80, placeholder="…"),
        rules=rules,
        tasks=[] if issues else tasks,
        issues=list(dict.fromkeys(issues)),
    )


def draft(source):
    if not isinstance(source, str) or not source.strip() or len(source) > MAX_SOURCE:
        raise ValueError(f"Enter a brief of 1 to {MAX_SOURCE:,} characters.")
    if any(not c.isprintable() and c not in "\r\n\t" for c in source):
        raise ValueError("Remove unsupported control characters from the brief.")
    graph = Graph(
        "spark-project",
        {"brief": lambda: source},
        [
            Step("clauses", ("brief",), _fragments, "1"),
            Step("intent", ("clauses",), _classify, "1"),
            Step("tasks", ("intent",), _tasks, "1"),
            Step("draft", ("intent", "tasks"), _assemble, "1"),
        ],
    )
    outcome = graph.run("draft")
    if not outcome["ok"]:
        raise ValueError("Could not read the brief. Try shorter steps or a checklist.")
    return outcome["result"]
