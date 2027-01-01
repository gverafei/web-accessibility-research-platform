"""Stopping needs more than half of the probability."""
import unittest

from harness.selection import likelier_repair, select

MANIFEST = {'mode': 'frozen', 'workers': [{'id': 'light'}, {'id': 'high'}]}
CONDITION = {'level': 6, 'selector': 'decisions'}


def answer(choice, **shares):
    return {'choice': choice, 'probabilities': [{'value': value.replace('_', ':'), 'probability': share}
                                                for value, share in shares.items()]}


class Provider:
    def __init__(self, action):
        self.action = action

    def decisions(self, run, account, key, evidence, questions):
        return {'topic': {'choice': 'education'}, 'purpose': {'choice': 'homepage'}, 'repair_context': {'choice': 'distributed'},
                'action': self.action, 'repair_focus': {'choice': 'labels'}}


def decide(action):
    return select(Provider(action), 'run', 'key', MANIFEST, CONDITION, {},
                  {'iteration': 3, 'axe': 48, 'blocked_actions': ['P2:light']})


class StopMajorityTests(unittest.TestCase):
    def test_split_repairs_beat_a_stop_without_majority(self):
        result = decide(answer('stop', stop=.44, P1_light=.21, P2_high=.35))
        self.assertEqual(result['selected'], 'P2:high')
        self.assertIn('more than half', result['stop_overruled'])
        self.assertEqual(result['answers']['action']['choice'], 'stop')

    def test_a_majority_stops(self):
        result = decide(answer('stop', stop=.61, P1_light=.05, P2_high=.34))
        self.assertEqual(result['selected'], 'stop')
        self.assertNotIn('stop_overruled', result)

    def test_exactly_half_is_not_a_majority(self):
        self.assertEqual(likelier_repair(answer('stop', stop=.5, P1_light=.5)), 'P1:light')

    def test_a_chosen_repair_and_an_answer_without_probabilities_are_kept(self):
        self.assertIsNone(likelier_repair(answer('P1:light', stop=.3, P1_light=.4, P2_high=.3)))
        self.assertIsNone(likelier_repair({'choice': 'stop'}))


if __name__ == '__main__':
    unittest.main()
