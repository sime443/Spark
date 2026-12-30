"""One strictly bounded shortlist, formed only from the original rankers' picks."""

from collections import Counter
from . import history, title_rank, model_rank
from .history_common import pinned, words

SIGNALS = {"A": "Title", "B": "Graph", "C": "Qwen"}


def source_lists(query, pool, titles, links, kind, margins=None, *, model_limit=3):
    if len(set(pool)) != len(pool) or not set(pool).issubset(titles):
        raise ValueError("Invalid candidate pool")
    args = (query, pool, titles, links, kind)
    lists = {"A": title_rank.recommend(*args), "B": history.recommend(*args)}
    if margins is not None:
        scored = [i for i in pool if i in margins]
        if pool and not scored:
            raise ValueError("Missing Qwen candidates")
        lists["C"] = model_rank.recommend(
            query, scored, titles, links, kind, margins=margins, limit=model_limit
        )
    return {k: [row["id"] for row in rows] for k, rows in lists.items()}


def distinctive(query, pool, titles, top):
    if not top:
        return False
    freq = Counter(w for i in pool for w in set(words(titles[i])))
    shared = set(words(query)[1:]) & set(words(titles[top[0]]))
    return any(len(w) >= 4 and freq[w] == 1 for w in shared)


def unique(order):
    return list(dict.fromkeys(order))


def fuse(query, pool, titles, lists, policy=None, *, allow_fourth=False):
    """Policies see ordered candidate IDs and a lexical flag, never reference edges."""
    pool = set(pool)
    if not pool:
        return []
    if not {"A", "B"}.issubset(lists) or not set(lists).issubset(SIGNALS):
        raise ValueError("Missing or unexpected ranker")
    for name, group in lists.items():
        limit = 4 if name == "C" and allow_fourth else 3
        if (
            len(group) > limit
            or len(set(group)) != len(group)
            or not set(group) <= pool
        ):
            raise ValueError("Invalid shortlist")
    a, b, c = lists["A"], lists["B"], lists.get("C", [])
    union = unique(c + b + a)
    match = {i: pinned(query, titles[i]) for i in union}
    pins = sorted((i for i in union if match[i]), key=match.get, reverse=True)
    rare = distinctive(query, pool, titles, a)
    if c and policy:
        order = policy(a, b, c, rare)
    elif not c:
        # Model-free review reserves one place for a distinctive match when possible.
        order = b[:2] + (a[:1] if rare else []) + b + a
    else:
        raise ValueError("Choose a fusion policy")
    picks = unique(pins + order + union)[:3]
    if len(picks) != min(3, len(pool)) or not set(picks).issubset(union):
        raise ValueError("Incomplete or ineligible combined ranking")
    result = []
    for i in picks:
        positions = {k: rows.index(i) + 1 for k, rows in lists.items() if i in rows}
        why = {2: "Exact title", 1: "Title in this request"}.get(match[i])
        if not why and rare and i == a[0]:
            why = "Distinctive title term"
        if not why:
            why = (
                "Multiple matches"
                if len(positions) > 1
                else {
                    "A": "Title similarity",
                    "B": "History and recency",
                    "C": "Model suggestion",
                }[next(iter(positions))]
            )
        result.append(dict(id=i, reason=why, strong=bool(match[i]), signals=positions))
    return result
