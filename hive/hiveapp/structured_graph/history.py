"""Structured Graphing ranker. Evidence comes from titles and previous links."""

from collections import defaultdict
import math
from .engine import Graph, Step
from .history_common import shortlist, titles_for

METHOD = "B"


def recommend(query, pool, titles, links, kind, margins=None):
    if not pool:
        return []

    def similarity(q):
        return [[i, v] for i, v in titles_for(q, sorted(titles), titles).items()]

    def evidence(edges, similar):
        values = dict(similar)
        outgoing = defaultdict(set)
        for src, target in edges:
            if target in values:
                outgoing[src].add(target)
        return [
            [i, len(outgoing[i]), max((values[j] for j in outgoing[i]), default=0)]
            for i in pool
        ]

    def order(q, similar, support):
        values = dict(similar)
        prior = {i: (uses, neighbor) for i, uses, neighbor in support}
        scores, reasons = {}, {}
        for position, i in enumerate(sorted(pool, reverse=True)):
            uses, neighbor = prior[i]
            weights = {
                "Recent task": 0.40 * math.exp(-position / 3),
                f"{uses} earlier link" + ("s" if uses != 1 else ""): 0.35
                * min(1.0, math.log2(1 + uses) / 2),
                "Similar title": 0.25 * values[i],
                "Linked to similar work": 0.15 * neighbor,
            }
            scores[i] = sum(weights.values())
            reasons[i] = max(weights, key=weights.get)
        return shortlist(q, pool, titles, scores, reasons)

    flow = Graph(
        "spark-history",
        {"query": lambda: query, "edges": lambda: links},
        [
            Step("similar", ("query",), similarity, "1"),
            Step("support", ("edges", "similar"), evidence, "1"),
            Step("picks", ("query", "similar", "support"), order, "1"),
        ],
    )
    result = flow.run("picks")
    if not result["ok"]:
        raise ValueError("Invalid history graph")
    return result["result"]
