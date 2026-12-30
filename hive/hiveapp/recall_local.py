"""Edit the two assignments below to try reviewed, local Memory rankers.

The examples are off by default. Keep functions pure and stateless. They can
receive private text. See docs/RECALL.md before enabling either in a fork.
"""
from .recall_policy import Query, Ranker


def phrase_only(query: Query) -> list[int]:
    """Graph example. Require the whole phrase, newest first."""
    phrase = query.text.strip().casefold()
    return [s.id for s in reversed(query.sources) if phrase and phrase in s.text.casefold()][:5]


def sibling_replies(query: Query) -> list[int]:
    """Chimera example. Look for another reply to the same question."""
    parents = {s.parent for s in query.sources if s.id in query.baseline and s.parent}
    return [s.id for s in reversed(query.sources)
            if s.parent in parents and s.id not in query.baseline][:5]


GRAPH: Ranker | None = None
CHIMERA: Ranker | None = None
