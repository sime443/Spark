"""Rank eligible candidates by Qwen's Yes minus No logit. Always pin explicit titles."""

import math
from .history_common import shortlist

METHOD = "C"


def recommend(query, pool, titles, links, kind, margins=None, *, limit=3):
    if not pool:
        return []
    if margins is None or any(
        i not in margins or not math.isfinite(margins[i]) for i in pool
    ):
        raise ValueError("Missing or invalid model scores")
    reasons = {i: "Qwen title match" for i in pool}
    return shortlist(query, pool, titles, margins, reasons, limit=limit)
