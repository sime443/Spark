"""In-memory, single-stream retrieval on caller-approved notes.

One instance per visibility scope. The caller must rebuild on any revocation.
Graph uses direct note/term paths, Chimera adds support from one prior reply
edge. These are experimental rankers, sensitive to local vocabulary.
Before indexing a reply, score its masked wording against older notes only.
This tests parent recovery, not usefulness, worker adoption or agreement.
"""
from collections import Counter, defaultdict, deque
from heapq import nlargest
from math import log, sqrt
from random import Random
import re
from threading import RLock
from unicodedata import normalize


_REFERENCES = re.compile(
    r"(?i)(?:https?://|www\.)\S+|(?:@|#)\s*[\w.-]+|"
    r"\b(?:event|note|parent|reply|thread|id)[\s_:#=-]*\d+\b|\b\w*\d\w*\b"
)
_WORDS = re.compile(r"[^\W\d_]+")
_STOP = frozenset("""
    the and but for with without this that you your our their they them where when who
    before after how can could would should was were has have had will from there are
    just into about not more one his her its only here what these those which also
    this have been then than any all may now same some other out over two still need
    reply replies note notes thread parent event post posted said says responding
""".split())
_SIGNALS = ("idf", "bm25", "coverage", "phrase", "freshness", "support", "extra")
_START = {
    "graph": (34, 24, 16, 12, 14),
    "chimera": (23, 18, 12, 10, 12, 11, 14),
}
_BLOCK = 8
_POOL = 6
_WIDTH = 64


def _tokens(text):
    # A submission can have 4,000 characters in each of two fields and a review.
    # Index the review as well as the opening paragraph.
    cleaned = _REFERENCES.sub(" ", normalize("NFKC", text[:16384]).casefold())
    return [w for w in _WORDS.findall(cleaned) if 2 <= len(w) <= 48 and w not in _STOP]


def _rank(rows, weights):
    # Stable ties follow the literal ranking. The ID is only an opaque label.
    return nlargest(5, rows, key=lambda i: sum(w*x for w, x in zip(weights, rows[i])))


def _rr(order, truth):
    return 1 / (1 + order.index(truth)) if truth in order else 0.0


class _Score:
    def __init__(self):
        self.hit1 = self.hit5 = self.n = 0
        self.total = 0.0

    def add(self, reward):
        self.n += 1
        self.hit1 += reward == 1
        self.hit5 += reward > 0
        self.total += reward

    def report(self):
        return dict(hit1=self.hit1, hit5=self.hit5, mrr5=round(self.total / (self.n or 1), 6))


class _Population:
    """Keep the incumbent and test challengers on identical blocks of future replies."""

    def __init__(self, op, rng):
        self.op, self.rng = op, rng
        self.pool = [_START[op]]
        specialists = (0, 1, 2, 3, 4) if op == "graph" else (0, 3, 4, 5, 6)
        for i in specialists:
            # Start with specialists as well as a balanced incumbent.
            weights = list(self.pool[0])
            weights[i] += 145
            self.pool.append(tuple(weights))
        self.version = self.generation = 0
        self._clear_block()
        self.reset_metrics()

    def _clear_block(self):
        self.wins = [0] * _POOL
        self.totals = [0.0] * _POOL
        self.seen = 0

    def reset_metrics(self):
        self.frozen = self.pool[0]
        self.score = _Score()
        self.control = _Score()
        self.promotions = self.mutations = 0

    def predict(self, rows):
        # All choices, including the fixed control, precede learning the label.
        return [_rank(rows, w) for w in self.pool], _rank(rows, self.frozen)

    def observe(self, predictions, truth, case, events):
        rankings, control = predictions
        rewards = [_rr(order, truth) for order in rankings]
        self.score.add(rewards[0])
        self.control.add(_rr(control, truth))
        self.seen += 1
        for i, reward in enumerate(rewards):
            self.totals[i] += reward
            self.wins[i] += reward > rewards[0]
        if self.seen < _BLOCK:
            return

        order = sorted(range(_POOL), key=self.totals.__getitem__, reverse=True)
        winner = order[0]
        gain = self.totals[winner] - self.totals[0]
        promoted = gain >= 0.5 and self.wins[winner] >= 2
        if promoted:
            self.version += 1
            self.promotions += 1
        else:
            order.remove(0)
            order.insert(0, 0)
        # Two lowest non-incumbents give way to mutations of the survivors.
        next_pool = [self.pool[i] for i in order[:-2]]
        for other in next_pool[1:3]:
            a_size, b_size = sum(next_pool[0]), sum(other)
            child = [a/a_size + b/b_size for a, b in zip(next_pool[0], other)]
            change = self.rng.randrange(len(child))
            child[change] *= self.rng.choice((0.2, 0.45, 2.5, 5.0))
            total = sum(child)
            next_pool.append(tuple(max(1, round(1000 * w / total)) for w in child))
        self.pool = next_pool
        self.generation += 1
        self.mutations += 2
        events.append(dict(op=self.op, case=case, generation=self.generation,
                           promoted=promoted, version=self.version, mutations=2,
                           block_gain=round(gain / _BLOCK, 6), block_size=_BLOCK))
        self._clear_block()

    def report(self):
        weights = self.pool[0]
        return dict(**self.score.report(), frozen=self.control.report(),
                    version=self.version, mutations=self.mutations,
                    promotions=self.promotions, generation=self.generation,
                    weights={k: round(w/sum(weights), 5) for k, w in zip(_SIGNALS, weights)})


class Living:
    def __init__(self, seed=44):
        self._lock = RLock()
        self._arms = {op: _Population(op, Random(seed + j)) for j, op in enumerate(_START)}
        self._docs = {}
        self._postings = defaultdict(list)
        self._parent = {}
        self._authors = set()
        self._latest = deque(maxlen=5)
        self._length = 0
        self.begin_live()

    def begin_live(self):
        """Snapshot controls and reset measurements. Keep the index and candidate pool."""
        with self._lock:
            self._start = len(self._docs)
            self._search, self._recency = _Score(), _Score()
            self._roots = self._missing = self._empty = 0
            self._events = deque(maxlen=16)
            for arm in self._arms.values():
                # Exclude warm-up examples even from the first live comparison.
                arm._clear_block()
                arm.reset_metrics()

    def _features(self, words):
        q = [w for w in _tokens(words) if w not in self._authors][:48]
        unique = set(q)
        n = len(self._docs)
        if not unique or not n:
            return {}
        avg = self._length / n or 1.0
        literal = defaultdict(float)
        bm = defaultdict(float)
        for term in sorted(unique):
            postings = self._postings.get(term, ())
            idf = 1 + log((n + 1)/(len(postings) + 1))
            for i, count in postings:
                length = self._docs[i][1]
                literal[i] += idf
                bm[i] += idf * count * 2.2 / (count + 1.2 * (0.25 + 0.75 * length / avg))
        if not literal:
            return {}
        # Require a direct text match, even for the kinship ranker.
        top = nlargest(_WIDTH, literal, key=lambda i: (literal[i], self._docs[i][0]))
        lex_max, bm_max = literal[top[0]], max(bm.values())
        phrases = set(zip(q, q[1:]))
        matches, rows = {}, {}
        for i in top:
            position, _, terms, pairs = self._docs[i]
            matches[i] = unique & terms
            rows[i] = [literal[i]/lex_max, bm[i]/bm_max, len(matches[i])/len(unique),
                       len(phrases & pairs)/(len(phrases) or 1),
                       1/sqrt(n - position), 0.0, 0.0]
        # Strongest supporting relative in the shortlist, never a vote per child.
        for i in top:
            j = self._parent.get(i)
            if j not in rows:
                continue
            for a, b in ((i, j), (j, i)):
                rows[a][5] = max(rows[a][5], rows[b][0])
                rows[a][6] = max(rows[a][6], len(matches[b] - matches[a])/len(unique))
        return rows

    def ingest(self, id: int, author: str, words: str, parent: int | None):
        """Idempotent by ID. Missing/forward parents are excluded, never backfilled."""
        with self._lock:
            if id in self._docs:
                return
            if parent is None or parent == 0:
                self._roots += 1
            elif parent not in self._docs:
                self._missing += 1
            else:
                # No current metadata is supplied to feature extraction or ranking.
                rows = self._features(words)
                guesses = {op: arm.predict(rows) for op, arm in self._arms.items()}
                plain, recent = list(rows)[:5], list(self._latest)
                self._empty += not rows
                self._search.add(_rr(plain, parent))
                self._recency.add(_rr(recent, parent))
                for op, arm in self._arms.items():
                    arm.observe(guesses[op], parent, self._search.n, self._events)
                self._parent[id] = parent

            self._authors.update(_tokens(author))
            tokens = [w for w in _tokens(words) if w not in self._authors]
            self._docs[id] = (len(self._docs), len(tokens), set(tokens), set(zip(tokens, tokens[1:])))
            self._length += len(tokens)
            for term, count in Counter(tokens).items():
                self._postings[term].append((id, count))
            self._latest.appendleft(id)

    def query(self, op: str, q: str, actor: str):
        """actor does not affect ranking. Visibility must be enforced upstream."""
        with self._lock:
            rows = self._features(q)
            if op == "search":
                return list(rows)[:5]
            if op in self._arms:
                return _rank(rows, self._arms[op].pool[0])
            return []

    def recent(self):
        with self._lock:
            return list(self._latest)

    def stats(self):
        with self._lock:
            return dict(notes=len(self._docs), added=len(self._docs) - self._start,
                        cases=self._search.n, roots=self._roots, missing=self._missing,
                        no_match=self._empty, search=self._search.report(),
                        recent5=self._recency.report(), events=[dict(e) for e in self._events],
                        **{op: arm.report() for op, arm in self._arms.items()})
