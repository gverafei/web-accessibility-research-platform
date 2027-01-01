"""A refused selector answer is recorded and never replaced by another choice (3ds.com)."""
import unittest

from harness.selection import select

MANIFEST = {'mode': 'frozen', 'workers': [{'id': 'light'}, {'id': 'high'}]}
CONDITION = {'level': 6, 'selector': 'decisions'}


class Provider:
    def __init__(self, refused):
        self.refused = refused

    def decisions(self, run, account, key, evidence, questions):
        answers = {'topic': 'technology', 'purpose': 'homepage', 'repair_context': 'isolated',
                   'action': 'P4:high', 'repair_focus': 'semantics'}
        return {name: ({'type': 'refusal'} if name in self.refused else {'choice': value})
                for name, value in answers.items()}


class SelectorRefusalTests(unittest.TestCase):
    def test_refused_action_while_stop_is_withheld_stops_with_a_recorded_reason(self):
        state = {'iteration': 3, 'axe': 1, 'regeneration_required': True,
                 'blocked_actions': ['P1:light', 'P1:high', 'P2:light', 'P2:high']}
        result = select(Provider({'action'}), 'run', 'key', MANIFEST, CONDITION, {}, state)
        self.assertNotIn('stop', result['available'])
        self.assertEqual(result['selected'], 'stop')
        self.assertEqual(result['refused'], ['action'])
        self.assertIn('declined every admissible action while stopping was withheld', result['stop_reason'])

    def test_refused_advisory_question_keeps_the_chosen_action(self):
        result = select(Provider({'repair_focus', 'topic'}), 'run', 'key', MANIFEST, CONDITION, {},
                        {'iteration': 2, 'axe': 1})
        self.assertEqual(result['selected'], 'P4:high')
        self.assertEqual(result['refused'], ['repair_focus', 'topic'])
        self.assertNotIn('repair_focus', result)


if __name__ == '__main__':
    unittest.main()
