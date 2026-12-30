"""Induce project vocabulary from eligible titles and prior uses on each request."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from . import priority
from .priority_common import rank as baseline
from .term_vectors import terms, tokens


def phrases(title):
    words = tokens(title)
    return {a + " " + b for a, b in zip(words, words[1:])}


def root(word):
    # Normalize simple English inflections, leaving the original word for badges.
    for ending in ("ing", "ed", "es", "s"):
        if word.endswith(ending) and len(word) - len(ending) >= 4:
            return word[: -len(ending)]
    return word


@dataclass(frozen=True)
class Evidence:
    task: int
    reason: str
    phrase: str = ""
    anchor: str = ""


class Vocabulary:
    """A profile is a source's words plus those from earlier work using it."""

    def __init__(self, query, pool, titles, links, lists, affinities, base):
        self.pool = set(pool)
        self.model = lists["C"]
        self.recent = set(sorted(pool, reverse=True)[:3]) | set(lists["B"])
        self.leaders = [r["id"] for r in base]
        self.topic = bool(base[0]["signals"].get("topic"))
        self.query = terms(query)
        self.words = {i: terms(titles[i]) for i in self.pool}
        self.profiles = {
            i: Counter({root(w) for w in self.words[i]}) for i in self.pool
        }
        self.direct = Counter(w for prof in self.profiles.values() for w in prof)
        self.uses = defaultdict(set)
        self.parents = defaultdict(set)
        self.pairs = Counter()
        incoming = phrases(query)
        for i, j in set(links):
            if i in self.pool and j in titles and i != j:
                self.uses[i].add(j)
                self.parents[j].add(i)
                self.profiles[i].update({root(w) for w in terms(titles[j])})
                self.pairs.update((i, w) for w in incoming & phrases(titles[j]))
        self.frequency = Counter(w for prof in self.profiles.values() for w in prof)
        self.affinities = affinities
        self.supported = (
            self.leaders[0] == max(pool)
            and self.leaders[0] in self.model[:3]
            and self.leaders[0] in lists["B"]
            and bool(self.uses.get(self.leaders[1]))
        )

    def usage(self):
        """Recognize earlier requests that introduced language for a solution."""
        if self.pairs:
            i, w = max(self.pairs, key=lambda k: (self.pairs[k], k))
            return Evidence(i, "Phrase from prior use", w)
        matched = []
        for i, profile in self.profiles.items():
            direct = {root(w) for w in self.words[i]}
            for term in self.query:
                w = root(term)
                if w not in profile:
                    continue
                if (
                    w in direct
                    and self.direct[w] == 1
                    and (
                        i in self.model[:2]
                        or i == max(self.pool)
                        or profile[w] >= 2
                        or i in self.recent
                        and self.frequency[w] > 1
                    )
                ):
                    matched.append((True, profile[w], i, term))
                elif w not in direct and self.frequency[w] <= 2:
                    if profile[w] >= 2 or i in self.model[:2]:
                        matched.append((False, profile[w], i, term))
        if matched:
            direct_hit, _, i, w = max(matched)
            reason = (
                "Distinctive project term" if direct_hit else "Learned from prior use"
            )
            return Evidence(i, reason, w)

    def continuity(self):
        """Resolve ambiguous wording with the most recent unambiguous reuse."""
        if self.parents:
            latest = self.parents[max(self.parents)]
            if len(latest) == 1:
                i = next(iter(latest))
                if i in self.model[:2] and i in self.leaders:
                    return Evidence(i, "Recent reuse backed by Qwen")

    def relative(self):
        """Recover a source when two linked titles share a learned word family."""
        lead = self.leaders[0]
        direct = {root(w) for w in self.words[lead]}
        candidates = []
        for i in self.parents.get(lead, ()):
            shared = [w for w in self.words[i] if root(w) in direct]
            if shared and i not in self.leaders[:2]:
                candidates.append((len(shared), i, shared[0]))
        if candidates:
            _, i, w = max(candidates)
            return Evidence(i, "Source with shared terminology", w)

    def projection(self, threshold=0.25):
        """Allow one strong alignment or two distinct words with weaker support."""
        counts = Counter(w for doc in self.words.values() for w in doc)
        candidates = []
        for i in self.recent:
            anchors = defaultdict(list)
            for u, j, score in self.affinities.get(i, ()):
                anchor = self.words[i][j]
                if counts[anchor] == 1:
                    anchors[anchor].append((score, self.query[u]))
            for word, rows in anchors.items():
                strength, term = max(rows)
                if strength >= threshold or len({w for _, w in rows}) >= 2:
                    candidates.append((sum(x for x, _ in rows), i, term, word))
        if candidates:
            _, i, term, w = max(candidates)
            return Evidence(i, "Inferred word similarity", term + " ~ " + w, w)

    def decide(self, learn_links, learn_vectors):
        if self.topic:
            # Keep explicit topic matches unless the leading title itself used
            # a solution that the model and the reuse history both support.
            if learn_links:
                recent = self.continuity()
                if recent and recent.task in self.parents.get(self.leaders[0], ()):
                    return 0, recent
                match = self.usage()
                if match and match.task == self.leaders[0]:
                    return 0, match
            return None
        match = self.usage() if learn_links else None
        projected = self.projection() if learn_vectors else None
        if match:
            return 0, match
        if (
            projected
            and projected.task != self.leaders[0]
            and (
                projected.task in self.model[:2]
                or self.profiles[projected.task][root(projected.anchor)] >= 2
            )
        ):
            return 0, projected
        if learn_links:
            recent = self.continuity()
            if recent and recent.task != self.leaders[0]:
                return 0, recent
        if self.supported:
            choice = projected or (self.relative() if learn_links else None)
            if choice and choice.task not in self.leaders[:2]:
                return 2, choice
        # Explore only when the current first pair and third result already
        # duplicate the model's shortlist. Keep independent third choices.
        if (
            learn_vectors
            and len(self.model) >= 3
            and self.leaders[2] == self.model[2]
            and set(self.model[:2]) == set(self.leaders[:2])
        ):
            weak = self.projection(0.20)
            if weak and weak.task not in self.leaders[:2]:
                return 2, weak
            latest = max(self.model)
            if latest > max(self.leaders) and latest not in self.uses:
                return 2, Evidence(latest, "Recent alternative from Qwen")
        return None


def rank(query, pool, titles, links, kind, lists, affinities, policy):
    base = baseline(query, pool, titles, links, kind, lists, priority.choose)
    if (
        kind != "solution"
        or not lists.get("C")
        or len(base) < 3
        or any(r["strong"] for r in base)
    ):
        return base
    vocab = Vocabulary(query, pool, titles, links, lists, affinities, base)
    change = policy(vocab)
    if change is None:
        return base
    place, pick = change
    if pick.task not in vocab.pool or place not in (0, 2):
        raise ValueError("Invalid vocabulary nomination")
    signals = dict(next((r["signals"] for r in base if r["id"] == pick.task), {}))
    signals.update(
        {k: g.index(pick.task) + 1 for k, g in lists.items() if pick.task in g}
    )
    if vocab.uses.get(pick.task):
        signals["uses"] = len(vocab.uses[pick.task])
    if pick.phrase:
        signals["term"] = pick.phrase
    rows = [r for r in base if r["id"] != pick.task]
    rows.insert(
        place, dict(id=pick.task, reason=pick.reason, strong=False, signals=signals)
    )
    return rows[:3]
