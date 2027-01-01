import tempfile
import unittest

from harness.progress_continuation import choose
from harness.store import Store

PERFECT = {'max_axe': 0, 'min_lighthouse': 100, 'max_ibm': 0}


class Provider:
    campaign = 'fixture'

    def decisions(self, *args, **kwargs):
        raise AssertionError('Runs without targets decide deterministically')


def run(history, candidate, regressions=None):
    findings = {'candidate': candidate, 'improvement': {'regressions': regressions or []}}
    limits = {'targets_enabled': False, 'stop_at_targets': True, 'targets': PERFECT}
    with tempfile.TemporaryDirectory() as tmp:
        return choose(Store(tmp), Provider(), 'run', 'k', None, history, limits, findings)['data']


class OptionalTargetsTest(unittest.TestCase):
    def test_keeps_improving_after_classic_thresholds_are_met(self):
        data = run([{'retained': True}], {'axe': 3, 'lighthouse': 95, 'ibm': 4, 'ibm_score': 90})
        self.assertEqual((data['action'], data['reason']), ('continue', 'improving_without_targets'))

    def test_stops_when_nothing_measurable_is_left(self):
        data = run([{'retained': True}], {'axe': 0, 'lighthouse': 100, 'ibm': 0, 'ibm_score': 97})
        self.assertEqual((data['action'], data['reason']), ('stop', 'nothing_measurable_left'))

    def test_stops_after_three_candidates_without_gain(self):
        history = [{'retained': True}, {'retained': False}, {'retained': False}, {'retained': False}]
        data = run(history, {'axe': 2, 'lighthouse': 96, 'ibm': 1, 'ibm_score': 98})
        self.assertEqual((data['action'], data['reason']), ('stop', 'three_candidates_without_improvement'))

    def test_two_candidates_without_gain_still_continue(self):
        data = run([{'retained': True}, {'retained': False}, {'retained': False}],
                   {'axe': 2, 'lighthouse': 96, 'ibm': 1, 'ibm_score': 98})
        self.assertEqual(data['action'], 'continue')


if __name__ == '__main__':
    unittest.main()
