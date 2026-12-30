from threading import Barrier, get_ident
from unittest import TestCase

from . import comparison as pair, observer


def sample():
    tasks = {i: dict(title=title, state='done' if i < 4 else 'working',
                     parent=0, owner='PRIVATE', actor='PRIVATE')
             for i, title in enumerate(('', 'Colour palette', 'Palette renderer',
                                       'Layout draft', 'Refresh palette layout')) if i}
    return dict(revision=3, tasks=tasks, links=[(2, 3, 'solution')], accepted={1, 2, 3},
                linkMax=4, explicit=[], guesses='must be excluded')


def fixed(t, view, kind):
    return [dict(source=i, reason='terms') for i in (1, 2)]


class ComparisonChecks(TestCase):
    def test_workers_are_concurrent_and_receive_distinct_minimal_views(self):
        board = sample()
        seen = {}
        barrier = Barrier(2, timeout=4)

        def ranker(t, view, kind):
            self.assertEqual(set(view), {'tasks', 'accepted', 'links'})
            self.assertEqual(set(view['tasks'][t]), {'title', 'state', 'parent'})
            self.assertEqual(view, pair.inputs(board))
            seen[get_ident()] = view
            view['tasks'][t]['title'] += ' revised'
            barrier.wait()
            self.assertEqual(view['tasks'][t]['title'], 'Refresh palette layout revised')
            return fixed(t, view, kind)

        a, b = pair.forecast((4,), board, ranker)
        self.assertEqual(len(seen), 2)
        self.assertEqual(board['tasks'][4]['title'], 'Refresh palette layout')
        self.assertEqual(a[4]['source'], 1)
        self.assertEqual(b[4]['source'], 2)
        self.assertEqual(b[4]['path'], [2, 3])

    def test_control_is_graph_and_exact_match_survives(self):
        board = sample()
        board['tasks'][4]['title'] = board['tasks'][1]['title']
        a, b = pair.forecast((4,), board, observer.options)
        self.assertEqual(a[4], observer.suggestions(4, board)[0])
        self.assertEqual(a[4]['source'], 1)
        self.assertEqual(a[4], b[4])

    def test_kinship_ignores_branch_and_unaccepted_work_and_survives_cycles(self):
        board = sample()
        board['links'] += [(1, 2, 'branch'), (1, 4, 'solution'), (4, 2, 'solution')]
        self.assertEqual(list(pair.paths(pair.family(board), 1)), [])
        self.assertEqual(list(pair.paths(pair.family(board), 3)), [(3, 2)])
        board['links'] += [(1, 2, 'solution'), (3, 1, 'solution')]
        self.assertEqual(list(pair.paths(pair.family(board), 1)), [(1, 2), (1, 3)])

    def test_links_must_be_new_eligible_and_in_time(self):
        board = sample()
        start = pair.advance(None, board, 'start', fixed)
        self.assertIs(pair.advance(start, board, 'same', fixed), start)
        board.update(revision=4, explicit=[(3, 1, 4), (5, 5, 4)], linkMax=5)
        board['links'].append((2, 4, 'branch'))
        board['accepted'].add(5)
        mid = pair.advance(start, board, 'next', fixed)
        self.assertFalse(mid['cases']['4']['later'])
        board.update(revision=5, explicit=[(6, 2, 4)], linkMax=6)
        board['accepted'].add(4)
        board['tasks'][4]['state'] = 'done'
        end = pair.advance(mid, board, 'end', fixed)
        board.update(revision=6, explicit=[(7, 1, 4)], linkMax=7)
        after = pair.advance(end, board, 'after', fixed)
        score = pair.report(after, board['tasks'])
        self.assertEqual(score['cases']['4']['later'], [2])
        self.assertEqual((score['scored'], score['graph'], score['chimera'], score['different']), (1, 0, 1, 1))
        self.assertFalse(start['cases']['4']['later'])
        del board['tasks'][2]
        masked = pair.report(after, board['tasks'])
        self.assertEqual(masked['cases']['4']['chimera'], {'unavailable': True})
        self.assertEqual(masked['scored'], 0)
        with self.assertRaises(ValueError):
            pair.advance(after, sample(), 'rewind', fixed)

    def test_new_task_with_link_already_present_is_unscored(self):
        board = sample()
        start = pair.advance(None, board, 'start', observer.options)
        board['tasks'][5] = dict(board['tasks'][4])
        board['links'].append((2, 5, 'solution'))
        board.update(revision=4, explicit=[(5, 2, 5)], linkMax=5)
        new = pair.advance(start, board, 'next', observer.options)
        case = new['cases']['5']
        self.assertNotIn(2, case['eligible'])
        self.assertFalse(case['later'])
        for arm in ('graph', 'chimera'):
            self.assertNotEqual((case[arm] or {}).get('source'), 2)
        board.update(revision=5, explicit=[(6, 2, 5)], linkMax=6)
        self.assertFalse(pair.advance(new, board, 'again', observer.options)['cases']['5']['later'])
