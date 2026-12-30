"""Prospective paired observations. Predictors receive separate views of one read."""
from collections import defaultdict, deque
from concurrent.futures import ThreadPoolExecutor

from .structured_graph.history_common import words
from .structured_graph.priority_common import topics

POLICY = 'graph-kinship-01'
LEDGER = 'observer-pair-v1.json'
ACTIVE = {'open', 'working', 'review'}


def inputs(board):
    """No earlier predictions, results of the race, identities or activity fields."""
    return dict(tasks={i: {k: t[k] for k in ('title', 'parent', 'state')}
                       for i, t in board['tasks'].items()},
                accepted=set(board['accepted']), links=list(board['links']))


def family(board):
    # Same membership as lineage.js kinship, including accepted follow-ups.
    network = defaultdict(set)
    accepted = board['accepted']
    for a, b, kind in board['links']:
        if kind == 'solution' and a in accepted and b in accepted and a != b:
            network[a].add(b)
            network[b].add(a)
    return network


def paths(network, start):
    """Shortest paths, counting each relative once, even in a cycle."""
    seen = {start}
    queue = deque([(start,)])
    while queue:
        path = queue.popleft()
        for other in sorted(network.get(path[-1], ())):
            if other not in seen:
                seen.add(other)
                extended = path + (other,)
                yield extended
                queue.append(extended)


def features(title):
    # Only content words and Spark's established topic groups can support a path.
    omit = {'task', 'spark', 'hive', 'make', 'work', 'with', 'this', 'that',
            'what', 'when', 'should', 'there', 'will', 'from', 'have', 'into',
            'just', 'some', 'also', 'need', 'would', 'show', 'option', 'more'}
    return ({w for w in words(title) if len(w) >= 4 and w not in omit}
            | {'@' + t for t in topics(title)})


def inherited(t, view, ranked, network):
    """Require direct evidence plus corroboration from one accepted relative.

    An exact match wins. Otherwise only the strongest path counts, so the
    biggest family can't win by volume. Prefer a second aspect of the request
    or a source already in use. Break ties with the original Graph ordering.
    """
    default = ranked[0] if ranked else None
    if default and default['reason'] == 'exact':
        return default
    tasks = view['tasks']
    query = features(tasks[t]['title'])
    linked = {s for s, d, k in view['links'] if d == t and k == 'solution'}
    excluded = ({s for s, d, _ in view['links'] if d == t}
                | {d for s, d, _ in view['links'] if s == t})
    overlap = {i: features(tasks[i]['title']) & query for i in view['accepted']}
    order = {p['source']: n for n, p in enumerate(ranked)}
    best = None
    choice = default
    for i, match in overlap.items():
        if not match or i in excluded:
            continue
        for path in paths(network, i):
            other = path[-1]
            if not overlap[other] and other not in linked:
                continue
            extra = overlap[other] - match
            strength = 2 if extra or other in linked else 1
            distance = len(path) - 1
            # Beyond two steps, require complementary evidence. Avoid treating
            # two distant mentions of the same word as independent support.
            if distance > 2 and not extra:
                continue
            score = (strength / distance, -order.get(i, len(order)), len(match), i, -other)
            if best is None or score > best:
                best = score
                choice = dict(source=i, reason='lineage', path=list(path),
                              via='linked' if other in linked else 'extra' if extra else 'shared')
    return choice


def predict(ids, view, ranker, chimera):
    network = family(view) if chimera else None
    answers = {}
    for i in ids:
        options = ranker(i, view, 'solution')
        if chimera:
            pick = inherited(i, view, options, network)
        else:
            pick = options[0] if options else None
        answers[i] = pick
    return answers


def forecast(ids, board, ranker):
    # Each worker gets its own fresh input and re-runs Graph. Only the
    # coordinator sees both return values. A failed side cannot commit a pair.
    with ThreadPoolExecutor(max_workers=2, thread_name_prefix='spark-pair') as pool:
        a = pool.submit(predict, ids, inputs(board), ranker, False)
        b = pool.submit(predict, ids, inputs(board), ranker, True)
        return a.result(), b.result()


def advance(previous, board, now, ranker):
    rev = board['revision']
    if previous:
        if previous['policy'] != POLICY or previous['revision'] > rev:
            raise ValueError('Incompatible comparison ledger')
        if previous['revision'] == rev:
            return previous
    state = previous or dict(policy=POLICY, start=now, baseline=rev, cases={})
    cases = state['cases'].copy()
    fresh = tuple(i for i, task in board['tasks'].items()
                  if task['state'] in ACTIVE and str(i) not in cases)
    if fresh:
        a, b = forecast(fresh, board, ranker)
        for i in fresh:
            known = {s for s, d, _ in board['links'] if d == i}
            known.update(d for s, d, _ in board['links'] if s == i)
            cases[str(i)] = dict(revision=rev, at=now, graph=a[i], chimera=b[i],
                                 eligible=sorted(board['accepted'] - known), later={},
                                 watermark=board['linkMax'], closed=None)
    # A counted event must be a newly recorded reuse of a source that both
    # sides could have chosen. A branch, restore or follow-up cannot score.
    links = defaultdict(list)
    for link_id, src, dest in board['explicit']:
        links[dest].append((link_id, src))
    for key, case in cases.items():
        i = int(key)
        if case['revision'] >= rev or case['closed'] is not None:
            continue
        new = {str(s): rev for link_id, s in links[i]
               if link_id > case['watermark'] and s in case['eligible']
               and str(s) not in case['later']}
        closed = rev if i not in board['tasks'] or i in board['accepted'] else None
        if new or closed:
            cases[key] = {**case, 'later': {**case['later'], **new}, 'closed': closed}
    return {**state, 'cases': cases, 'revision': rev}


def report(state, tasks):
    rows = {}
    tally = dict(graph=0, chimera=0, scored=0, same=0, passes=0, different=0, settled=0)
    for key, case in state['cases'].items():
        if int(key) not in tasks:
            continue
        later = [int(s) for s in case['later'] if int(s) in tasks]
        row = dict(revision=case['revision'], later=later, closed=case['closed'])
        for arm in ('graph', 'chimera'):
            pick = case[arm]
            if pick and pick['source'] not in tasks:
                pick = {'unavailable': True}
            elif pick and any(x not in tasks for x in pick.get('path', ())):
                pick = dict(source=pick['source'], reason='lineage')
            row[arm] = pick
        a, b = case['graph'], case['chimera']
        row['different'] = (a or {}).get('source') != (b or {}).get('source')
        tally['different' if row['different'] else 'same' if a else 'passes'] += 1
        if later:
            tally['scored'] += 1
            if row['different']:
                tally['settled'] += 1
            for arm in ('graph', 'chimera'):
                if (case[arm] or {}).get('source') in later:
                    tally[arm] += 1
        rows[key] = row
    return dict(cases=rows, baseline=state['baseline'], start=state['start'], **tally)
