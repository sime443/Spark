"""Memory ranking API for trusted local functions and offline replay.

One Recall per authorized stream. The caller owns consent and visibility.
The application constructs a fresh stream on every search. See docs/RECALL.md.
"""
from collections.abc import Callable
from typing import NamedTuple

from .recall_engine import Living
from .recall_rank import rank as _builtin


class Source(NamedTuple):
    """IDs start at one, belong to this stream and expire with it."""
    id: int
    text: str
    parent: int | None


class Query(NamedTuple):
    """Past sources in insertion order, with this arm's built-in ranking."""
    text: str
    sources: tuple[Source, ...]
    baseline: tuple[int, ...]


Ranker = Callable[[Query], list[int] | tuple[int, ...]]


class RankingError(ValueError):
    """A local ranker failed. Only the built-in result is safe to reuse."""

    def __init__(self, message, baseline):
        super().__init__(message)
        self.baseline = baseline


def _choose(ranker: Ranker, query: Query) -> tuple[int, ...]:
    try:
        chosen = ranker(query)
    except Exception:
        # A ranker's exception may contain source text. Don't echo it.
        raise RankingError("Local ranker raised an exception.", query.baseline) from None
    if type(chosen) is not list and type(chosen) is not tuple:
        raise RankingError("Return a list or tuple of source IDs.", query.baseline)
    if len(chosen) > 5:
        raise RankingError("Return at most five source IDs.", query.baseline)
    ids = tuple(chosen)
    if any(type(i) is not int or not 1 <= i <= len(query.sources) for i in ids):
        raise RankingError("Return only integer IDs from this query.", query.baseline)
    if len(set(ids)) != len(ids):
        raise RankingError("Return distinct source IDs.", query.baseline)
    return ids


class Recall:
    """Single-stream, in-memory index. Rank a held-out query before adding it."""

    def __init__(self, *, graph: Ranker | None = None, chimera: Ranker | None = None):
        self._rankers = {"graph": graph, "chimera": chimera}
        self._engine = Living()
        self._sources: dict[str, Source] = {}

    def add(self, text: str, parent: int | None = None) -> int:
        """Append a source with an optional, already visible reply target."""
        if type(text) is not str:
            raise ValueError("Supply source text.")
        i = len(self._sources) + 1
        if parent is not None and (type(parent) is not int or not 1 <= parent < i):
            raise ValueError("Use a prior source ID or None for the parent.")
        self._engine.ingest(i, "", text, parent)
        self._sources[str(i)] = Source(i, text, parent)
        return i

    @property
    def replies(self) -> int:
        return self._engine.stats()["cases"]

    def rank(self, desk: str, query: str) -> tuple[int, ...]:
        """Return at most five IDs before the application's display rules."""
        if type(desk) is not str or desk not in self._rankers:
            raise ValueError("Choose graph or chimera.")
        if type(query) is not str:
            raise ValueError("Supply query text.")
        query = query[:4096]
        config = {"expand": 65, "diversity": 85} if desk == "chimera" else {}
        baseline = tuple(_builtin(self._engine, self._sources, desk, config, query, ""))
        ranker = self._rankers[desk]
        if ranker is None:
            return baseline
        return _choose(ranker, Query(query, tuple(self._sources.values()), baseline))
