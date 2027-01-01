import unittest

from harness.selection import worker_ladder

MANIFEST = {'workers': [{'id': 'luna-low'}, {'id': 'luna-high'}, {'id': 'sol'}]}
CONDITION = {'worker_id': 'luna-low'}
ALL = ['stop'] + [f'P{p}:{w}' for p in (1, 2, 4) for w in ('luna-low', 'luna-high', 'sol')]


class WorkerLadderTests(unittest.TestCase):
    def test_each_policy_starts_on_the_selected_worker(self):
        # P4 is the exception: only the strongest worker .
        self.assertEqual(worker_ladder(MANIFEST, CONDITION, ALL), ['stop', 'P1:luna-low', 'P2:luna-low', 'P4:sol'])

    def test_a_stalled_route_moves_that_policy_one_rung_up_only(self):
        available = [a for a in ALL if a != 'P2:luna-low']
        self.assertEqual(worker_ladder(MANIFEST, CONDITION, available),
                         ['stop', 'P1:luna-low', 'P2:luna-high', 'P4:sol'])

    def test_the_ladder_starts_from_the_selected_worker_even_if_it_is_not_first(self):
        self.assertEqual(worker_ladder(MANIFEST, {'worker_id': 'luna-high'}, ['P2:luna-low', 'P2:luna-high']),
                         ['P2:luna-high'])

    def test_a_policy_with_every_rung_retired_disappears(self):
        self.assertEqual(worker_ladder(MANIFEST, CONDITION, ['stop', 'P1:luna-low']), ['stop', 'P1:luna-low'])


if __name__ == '__main__':
    unittest.main()
