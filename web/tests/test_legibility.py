"""Color repairs that lower legibility are regressions (hostinger.com #160)."""
import unittest

from harness.legibility import feedback, regression, remember, reminder
from remediation_selection import admitted_improvement, improvement_evidence

LOSS = {'text': 'EN', 'required': 4.5, 'before': {'contrast': 12.1}, 'after': {'contrast': 1.2}}


def audit(*worse):
    return {'replay': {'diagnostics': {'text_legibility': {'status': 'completed', 'worse': list(worse)}}}}


class LegibilityTests(unittest.TestCase):
    def test_unreadable_text_blocks_a_better_count(self):
        evidence = improvement_evidence(0, 100, 0, 100, original_ibm=16, ibm=6)
        self.assertTrue(admitted_improvement('passed', (1,), (2,), improvement=evidence))
        evidence['regressions'].append(regression(audit(LOSS)))
        self.assertFalse(admitted_improvement('passed', (1,), (2,), improvement=evidence, incumbent_original=True))

    def test_the_model_is_told_which_text_and_why(self):
        text = feedback(audit(LOSS))
        self.assertIn('"EN"', text)
        self.assertIn('false positive', text)
        self.assertIn('too broad', text)  # tokeon.ru, nexon.com: a rule reached other texts

    def test_a_color_moved_toward_its_background_is_explained_only_when_the_text_failed(self):
        weak = {**LOSS, 'text': '2FA', 'before': {'contrast': 2.38}, 'after': {'contrast': 1.17}, 'faded': True}
        self.assertIn('wrong way', feedback(audit(LOSS, weak)))
        self.assertIn('opacity: 1', feedback(audit(weak)))
        self.assertNotIn('wrong way', feedback(audit(LOSS)))

    def test_sound_or_unmeasured_candidates_say_nothing(self):
        for data in (audit(), {}, None, {'replay': {'diagnostics': {}}}):
            self.assertIsNone(regression(data))
            self.assertEqual(feedback(data), '')


    def test_sound_texts_are_remembered_once_for_the_rest_of_the_run(self):
        from harness.legibility import remember, reminder
        sound = {'html': '<p></p>', 'text': 'Sale', 'before': {'color': '#eee', 'contrast': 14.1}, 'after': {'color': '#222', 'contrast': 1.1}, 'required': 4.5}
        weak = {**sound, 'html': '<b></b>', 'before': {'color': '#777', 'contrast': 4.0}}
        memory = []
        for _ in range(2):
            remember(memory, audit(sound))
            remember(memory, audit(weak))
        self.assertEqual(len(memory), 2)
        self.assertIn('already meet', reminder(memory[:1]))
        self.assertNotIn('need more contrast', reminder(memory[:1]))
        self.assertIn('need more contrast', reminder(memory[1:]))
        self.assertNotIn('already meet', reminder(memory[1:]))
        self.assertEqual(reminder([]), '')


class ScrolledHeaderTests(unittest.TestCase):
    """docker.com: menu text repaired to white for the top of the page, illegible once it scrolls."""
    LOST = {'html': '<span class="toggle-label"></span>', 'text': 'Products', 'required': 4.5, 'scrolled': True,
            'background': 'rgb(250, 247, 242)', 'before': {'color': 'rgb(16, 16, 16)', 'contrast': 17.81},
            'after': {'color': 'rgb(255, 255, 255)', 'contrast': 1.07},
            'states': [{'top': '<header class="site-header" data-over-dark=""></header>',
                        'scrolled': '<header class="site-header"></header>'}]}

    def data(self):
        return {'replay': {'diagnostics': {'text_legibility': {'worse': [self.LOST]}}}}

    def test_it_blocks_the_candidate_and_explains_both_states(self):
        self.assertEqual(regression(self.data())['after'], 1)
        text = feedback(self.data())
        self.assertIn('Both states must be legible', text)
        self.assertIn('data-over-dark', text)
        self.assertNotIn('went the wrong', text)

    def test_it_is_remembered_without_forbidding_the_repair(self):
        text = reminder(remember([], self.data()))
        self.assertIn('limit it to one state', text)
        self.assertNotIn('Do not change the color', text)


class MissingMeasurementTests(unittest.TestCase):
    def test_a_candidate_without_the_ibm_result_of_its_original_is_not_admitted(self):
        evidence = improvement_evidence(54, 94, 15, 97, original_ibm=376, ibm=None)
        self.assertEqual([r['metric'] for r in evidence['regressions']], ['IBM'])
        self.assertFalse(admitted_improvement('passed', (1,), (2,), improvement=evidence, incumbent_original=True))
        unmeasured = improvement_evidence(54, 94, 15, 97, original_ibm=None, ibm=None)
        self.assertTrue(admitted_improvement('passed', (1,), (2,), improvement=unmeasured, incumbent_original=True))


class ComboboxRoleTests(unittest.TestCase):
    def test_the_role_leaves_with_the_state_that_depends_on_it(self):
        from remediation_approaches import APPROACHES
        from remediation_patch_safety import rejection_reason
        html = '<form><input id="q" type="search" role="combobox" aria-expanded="false" aria-label="Search"></form>'
        role = {'action': 'remove_attribute', 'selector': '#q', 'name': 'role'}
        state = {**role, 'name': 'aria-expanded'}
        check = lambda operations: rejection_reason(html, role, APPROACHES[2], 'https://a.test/', None, operations=operations)
        self.assertIn('aria-expanded', check([role]))
        self.assertIsNone(check([role, state]))

    def test_a_generic_wrapper_loses_its_role_only_with_its_state(self):
        from remediation_approaches import APPROACHES
        from remediation_patch_safety import rejection_reason
        html = ('<nav><div class="t" role="button" aria-haspopup="true" aria-expanded="false"><a href="/a">A</a></div>'
                '<div class="t" role="button" aria-haspopup="true" aria-expanded="false"><a href="/b">B</a></div>'
                '<button id="b" role="button" aria-expanded="false">More</button></nav>')
        role = {'action': 'remove_attribute', 'selector': '.t', 'name': 'role'}
        state = {**role, 'name': 'aria-expanded'}
        check = lambda op, operations: rejection_reason(html, op, APPROACHES[2], 'https://a.test/', None, operations=operations)
        self.assertIn('aria-expanded', check(role, [role]))
        self.assertIn('aria-expanded', check(role, [role, {**state, 'selector': '.t:first-child'}]))
        self.assertIsNone(check(role, [role, state]))
        native = {**role, 'selector': '#b'}
        self.assertIsNone(check(native, [native]))


if __name__ == '__main__':
    unittest.main()
