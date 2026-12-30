"""Choose a complementary solution from existing model, graph and title evidence."""

from collections import Counter
from . import fusion
from .fusion_common import fuse


def lexical(a, c, rare):
    if rare and a[0] in c[2:]:
        return a[0], "Distinctive term backed by Qwen"


def structural(b, c, links):
    """Cover separate lines of work and trace the strongest suggestion upstream."""
    if len(c) < 3 or not b:
        return None
    anchors = set(c[:2])
    descendants = {t for s, t in links if s in anchors}
    if len(c) == 4 and c[2] in descendants and c[3] not in descendants:
        return c[3], "Separate line of work"
    parents = {s for s, t in links if t == c[0]} - anchors
    upstream = next((i for i in b if i in parents), None)
    if upstream is not None:
        return upstream, "Source of the leading suggestion"
    uses = Counter(s for s, _ in links)
    if uses[c[2]] > uses[b[0]]:
        return c[2], "More prior uses"
    return next(((i, "History and recency") for i in b if i not in anchors), None)


def rank(query, pool, titles, links, kind, lists, policy):
    if kind != "solution" or not lists.get("C"):
        return fuse(query, pool, titles, lists, fusion.choose)
    reasons = {}

    def choose(a, b, c, rare):
        choice = policy(a, b, c, rare, links)
        if choice:
            i, why = choice
            reasons[i] = why
            return c[:2] + [i] + b + a + c
        # A rare term earns a bonus only if the policy confirmed it.
        return fusion.choose(a, b, c[:3], False)

    rows = fuse(query, pool, titles, lists, choose, allow_fourth=True)
    for row in rows:
        if not row["strong"] and row["id"] in reasons:
            row["reason"] = reasons[row["id"]]
    return rows
