"""Title-only baseline. Break ties in favor of a more recent task."""

from .history_common import shortlist, titles_for

METHOD = "A"


def recommend(query, pool, titles, links, kind, margins=None):
    scores = titles_for(query, pool, titles)
    reasons = {i: "Similar title" if scores[i] > 0 else "Recent task" for i in pool}
    return shortlist(query, pool, titles, scores, reasons)
