"""Worker-defined ranking over an already authorized Living snapshot.

The caller supplies the same visibility scope used for Living and scores each
incoming example before ingesting it. Only Living's accepted past reply edges
can expand the shortlist. The records mapping may contain later records, but
those records, their contents and their links are never consulted.
"""
import re
from unicodedata import normalize

from .recall_engine import _SIGNALS, _START


_EXPLICIT = re.compile(
    r'(?i)(?:#\s*|\b(?:event|note|id)[\s:#-]+)([1-9][0-9]{0,15})\b'
)


def _percent(value):
    if type(value) is not int or not 0 <= value <= 100:
        raise ValueError('Use integers from 0 to 100.')
    return value


def validate(desk, config):
    """Return a fresh JSON-compatible config. Partial overrides stay partial."""
    if type(desk) is not str or desk not in _START:
        raise ValueError('Choose graph or chimera.')
    if type(config) is not dict or config.keys() - {'weights', 'expand', 'diversity', 'literal'}:
        raise ValueError('Use a config object with weights, expand, diversity, literal only.')
    allowed = _SIGNALS[:len(_START[desk])]
    raw = config.get('weights', {})
    if type(raw) is not dict or raw.keys() - set(allowed):
        raise ValueError('Allowed weight keys: ' + ', '.join(allowed))
    weights = {k: _percent(raw[k]) for k in allowed if k in raw}
    if len(weights) == len(allowed) and not any(weights.values()):
        raise ValueError('Keep at least one positive weight.')
    literal = config.get('literal', False)
    if type(literal) is not bool:
        raise ValueError('literal must be true or false.')
    return dict(weights=weights, expand=_percent(config.get('expand', 0)),
                diversity=_percent(config.get('diversity', 0)), literal=literal)


def _overlap(left, right):
    shared = len(left & right)
    return shared / (len(left) + len(right) - shared or 1)


def rank(engine, records, desk, config, q, actor, masked=False):
    """Read-only. Caller identity never supplies a score or an author match."""
    cfg = validate(desk, config)
    if type(q) is not str or type(masked) is not bool:
        raise ValueError('Expected query text and a boolean masked flag.')
    q = q[:4096]
    with engine._lock:
        docs = engine._docs

        def visible(i):
            return type(i) is int and i in docs and str(i) in records

        picked = []
        if cfg['literal'] and not masked:
            text = normalize('NFKC', q).strip()
            if re.fullmatch(r'[1-9][0-9]{0,15}', text):
                text = '#' + text
            for match in _EXPLICIT.finditer(text):
                i = int(match[1])
                if visible(i) and i not in picked:
                    picked.append(i)
                    if len(picked) == 5:
                        return picked

        # Living masks numeric IDs and author tokens even for ordinary search.
        # Rank directly on its features without training or changing its pool.
        features = engine._features(q)
        current = engine._arms[desk].pool[0]
        weights = current
        if cfg['weights']:
            total = sum(current)
            weights = tuple(cfg['weights'].get(k, 100 * v / total)
                            for k, v in zip(_SIGNALS, current))
        scores = {i: sum(w * v for w, v in zip(weights, row))
                  for i, row in features.items() if visible(i)}

        if cfg['expand']:
            bonuses = {}
            for child, value in scores.items():
                parent = engine._parent.get(child)
                if visible(parent) and value > 0:
                    bonuses[parent] = max(bonuses.get(parent, 0), value)
            for parent, value in bonuses.items():
                scores[parent] = scores.get(parent, 0) + value * cfg['expand'] / 100

        for i in picked:
            scores.pop(i, None)
        if not cfg['diversity']:
            return picked + sorted(scores, key=scores.get, reverse=True)[:5-len(picked)]

        # Stable ties preserve Living's feature order. Each extra parent appears
        # only once, after the direct hits. No author or id-based tie breaker.
        discount = cfg['diversity'] / 100
        similarity = dict.fromkeys(scores, 0.0)
        checked = 0
        while scores and len(picked) < 5:
            for chosen in picked[checked:]:
                terms = docs[chosen][2]
                for i in scores:
                    similarity[i] = max(similarity[i], _overlap(terms, docs[i][2]))
            checked = len(picked)
            winner = max(scores, key=lambda i: scores[i] * (1 - discount * similarity[i]))
            picked.append(winner)
            del scores[winner]
        return picked
