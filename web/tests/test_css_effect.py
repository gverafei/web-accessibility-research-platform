"""The next proposal learns that an applied CSS rule did not remove its finding (3ds.com)."""
import unittest

from css_effect import feedback, ineffective_css

RENDERED = '<body><div><p class="intro">A</p><p class="intro">B</p></div><p id="other">C</p></body>'
RULE = {'action': 'append_css', 'selector': 'p.intro', 'css': 'p.intro { color: #000000; }'}


def failure(target, rule='ibm:text_contrast_sufficient', key='rule'):
    return {key: rule, 'nodes': [{'target': [target], 'failure': 'Text contrast of 3.71'}]}


class IneffectiveCssTests(unittest.TestCase):
    def test_persistent_finding_on_a_covered_element_is_reported_once(self):
        items = ineffective_css([RULE], [failure('body > div > p:nth-of-type(1)'), failure('body > div > p:nth-of-type(2)')], RENDERED)
        self.assertEqual([(i['selector'], i['finding']) for i in items], [('p.intro', 'text_contrast_sufficient')])
        self.assertIn('!important', feedback(items))
        self.assertIn('3.71', feedback(items))

    def test_axe_findings_use_their_id(self):
        self.assertTrue(ineffective_css([RULE], [failure('.intro', 'color-contrast', 'id')], RENDERED))

    def test_other_elements_and_other_rules_are_not_reported(self):
        self.assertEqual(ineffective_css([RULE], [failure('#other')], RENDERED), [])
        self.assertEqual(ineffective_css([RULE], [failure('p.intro', 'ibm:aria_id_unique')], RENDERED), [])
        self.assertEqual(ineffective_css([{'action': 'set_attribute', 'selector': 'p.intro'}], [failure('p.intro')], RENDERED), [])

    def test_nothing_to_say_leaves_the_prompt_unchanged(self):
        self.assertEqual(feedback([]), '')


if __name__ == '__main__':
    unittest.main()
