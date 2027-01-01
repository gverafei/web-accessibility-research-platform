import unittest

from icon_evidence import with_icon_repairs

PAGE = ('<a href="/a">Read more <svg viewBox="0 0 9 9"></svg></a><button>Open <svg viewBox="0 0 9 9"></svg></button>'
        '<button><svg class="lone"></svg></button><a href="/b">Docs <svg id="one"></svg></a>')


def rule(patterns=(), targets=(), name='ibm:svg_graphics_labelled'):
    return {'rule': name, 'repeated_patterns': [{'pattern': value} for value in patterns],
            'nodes': [{'target': [value]} for value in targets]}


class IconEvidenceTests(unittest.TestCase):
    def test_decorative_icons_arrive_with_their_checked_operation(self):
        found = with_icon_repairs([rule(['svg[viewBox="0 0 9 9"]'], ['#one'])], PAGE)[0]['verified_repairs']
        self.assertEqual(found['icons'], 3)
        self.assertEqual([item['selector'] for item in found['operations']], ['svg[viewBox="0 0 9 9"]', '#one'])
        self.assertTrue(all(item['name'] == 'aria-hidden' for item in found['operations']))

    def test_an_icon_that_is_the_only_name_of_a_control_is_never_offered(self):
        found = with_icon_repairs([rule(['svg', 'svg.lone'])], PAGE)[0]
        self.assertNotIn('verified_repairs', found)
        self.assertEqual(len(found['icons_that_need_a_name']), 2)

    def test_a_mixed_pattern_yields_a_narrower_selector(self):
        page = PAGE + '<div class="menu"><a href="/c">Home <svg></svg></a><a href="/d">Help <svg></svg></a></div>'
        found = with_icon_repairs([rule(['svg'])], page)[0]
        self.assertEqual([item['selector'] for item in found['verified_repairs']['operations']], ['div.menu svg'])
        self.assertEqual(len(found['icons_that_need_a_name']), 1)

    def test_wrappers_that_hold_only_the_icon_do_not_count_as_levels(self):
        from bs4 import BeautifulSoup
        from remediation_patch_safety import decorative_svg
        nested = '<div>' * 6 + '<svg></svg>' + '</div>' * 6
        self.assertTrue(decorative_svg(BeautifulSoup(f'<section>{nested}<p>SMS Marketing</p></section>', 'html.parser'), 'svg'))
        logos = '<div><div><div><div><svg></svg></div><div><svg></svg></div></div></div></div>'
        self.assertFalse(decorative_svg(BeautifulSoup(f'<section>{logos}<p>Our integrations</p></section>', 'html.parser'), 'svg'))

    def test_text_beside_an_unnamed_button_does_not_allow_hiding_its_icon(self):
        page = '<div><button class="like"><svg></svg></button><p>Activate offer</p></div>'
        found = with_icon_repairs([rule(['svg'])], page)[0]
        self.assertNotIn('verified_repairs', found)
        self.assertIn('without an accessible name', found['icons_that_need_a_name'][0]['reason'])

    def test_the_operations_pass_the_safety_check(self):
        from types import SimpleNamespace
        from remediation_patch_safety import rejection_reason
        for item in with_icon_repairs([rule(['svg[viewBox="0 0 9 9"]'])], PAGE)[0]['verified_repairs']['operations']:
            self.assertIsNone(rejection_reason(PAGE, item, SimpleNamespace(step=1), 'https://example.test/', {}))

    def test_other_rules_are_unchanged(self):
        evidence = [rule(['svg'], name='color-contrast')]
        self.assertIs(with_icon_repairs(evidence, PAGE), evidence)


if __name__ == '__main__':
    unittest.main()
