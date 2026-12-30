"""Title and link features shared by the Spark history experiments."""

import math
import re
from collections import Counter

STOP = set(
    "a an and are as at be by can do for from have i in is it of on or that the this to we with you".split()
)


def words(text):
    return [w for w in re.findall(r"[^\W_]+", text.casefold()) if w not in STOP]


def features(text):
    parts = words(text)
    bag = Counter(parts)
    for word in parts:
        for i in range(len(word) - 2):
            bag["#" + word[i : i + 3]] += 0.5
    return bag


def titles_for(query, pool, titles):
    docs = {i: features(titles[i]) for i in pool}
    freq = Counter(token for doc in docs.values() for token in doc)

    def vector(words):
        v = {
            w: n * (1 + math.log((len(docs) + 1) / (freq[w] + 1)))
            for w, n in words.items()
        }
        scale = math.sqrt(sum(n * n for n in v.values())) or 1
        return {k: x / scale for k, x in v.items()}

    q = vector(features(query))
    return {
        i: sum(q.get(k, 0) * x for k, x in vector(doc).items())
        for i, doc in docs.items()
    }


def pinned(query, candidate):
    parts = words(candidate)
    if not parts:
        return 0
    if candidate.casefold().strip() == query.casefold().strip():
        return 2
    return int(
        len(parts) >= 2
        and " " + " ".join(parts) + " " in " " + " ".join(words(query)) + " "
    )


def shortlist(query, pool, titles, scores, reasons, *, limit=3):
    hits = {i: pinned(query, titles[i]) for i in pool}
    ranked = sorted(pool, key=lambda i: (hits[i], scores[i], i), reverse=True)
    return [
        dict(
            id=i,
            reason=(
                {2: "Exact title", 1: "Title in this request"}.get(hits[i])
                or reasons[i]
            ),
            strong=bool(hits[i]),
        )
        for i in ranked[:limit]
    ]
