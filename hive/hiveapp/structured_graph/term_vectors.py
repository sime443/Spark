"""Bounded alignment features from the same model's input embeddings.

The worker sends token positions and rounded similarities. No vectors or new
title pairs leave the worker. No task text or vectors are cached between calls.
"""

import math
import re
from collections import Counter
from typing import NamedTuple

# Exclude function words and common request verbs, independent of domain.
_STOP = frozenset(
    """
a an and are as at be by can do for from have i in is it of on or that the this to we with you
your our there theirs these those one two first second another other before through between its
instead after back who what where why when how was still both their everything thing things keep
use some only make give put add show should around want without something into look out any next
like has does would could which all just while allow let need about each than then also more over
they them doing done did will get got were not now off else being way own new again same
""".split()
)


def tokens(title):
    parts = re.findall(r"[^\W_]+(?:-[^\W_]+)*", title.casefold())
    return [
        w
        for w in parts
        if w not in _STOP
        and len(w) <= 32
        and (len(w) >= 3 or (len(w) == 2 and any(c.isdigit() for c in w)))
    ]


def terms(title):
    return sorted(set(tokens(title)))[:24]


class Batch(NamedTuple):
    scores: list
    affinities: list


def valid_matches(query, title, rows):
    a, b = terms(query), terms(title)
    return (
        isinstance(rows, list)
        and len(rows) <= 3 * len(b)
        and all(
            isinstance(row, list)
            and len(row) == 3
            and type(row[0]) is int
            and type(row[1]) is int
            and 0 <= row[0] < len(a)
            and 0 <= row[1] < len(b)
            and a[row[0]] != b[row[1]]
            and type(row[2]) in (int, float)
            and 0.15 <= row[2] <= 1.0
            for row in rows
        )
        and len({(i, j) for i, j, _ in rows}) == len(rows)
        and all(n <= 3 for n in Counter(j for _, j, _ in rows).values())
    )


def checked_batch(pairs, raw):
    if not isinstance(raw, dict):
        return None
    scores, matches = raw.get("scores"), raw.get("affinities")
    if (
        isinstance(scores, list)
        and isinstance(matches, list)
        and len(scores) == len(matches) == len(pairs)
        and all(type(x) in (float, int) and math.isfinite(x) for x in scores)
        and all(
            valid_matches(q, t, rows) if k == "solution" else rows == []
            for (k, q, t), rows in zip(pairs, matches, strict=True)
        )
    ):
        return Batch(scores, matches)
    return None


class Alignment:
    def __init__(self, model):
        self.model = model
        self.cache = {}

    def vector(self, word):
        import numpy as np
        from gguf import dequantize

        if word not in self.cache:
            ids = self.model.encode(" " + word)
            emb = self.model.embedding
            v = dequantize(emb.data[ids], emb.tensor_type).mean(axis=0)
            self.cache[word] = v / max(float(np.linalg.norm(v)), 1e-8)
        return self.cache[word]

    def match(self, kind, query, title):
        if kind != "solution":
            return []
        rows = []
        incoming = terms(query)
        for j, w in enumerate(terms(title)):
            anchor = self.vector(w)
            matches = []
            for i, word in enumerate(incoming):
                if word == w:
                    continue
                sim = round(float(self.vector(word) @ anchor), 5)
                if sim >= 0.15:
                    matches.append([i, j, min(1.0, sim)])
            rows.extend(sorted(matches, key=lambda r: -r[2])[:3])
        return rows
