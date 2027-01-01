import unittest
from bs4 import BeautifulSoup
from remediation_patch_safety import named_control_icon, rejection_reason


class NamedControlIconTests(unittest.TestCase):
    """Hiding an icon inside a named control is allowed."""

    def hide(self, selector):
        return {'action': 'set_attribute', 'name': 'aria-hidden', 'value': 'true', 'selector': selector}

    def test_icon_inside_named_link_may_be_hidden(self):
        html = '<a href="/" class="logo"><svg><path/></svg> PHP</a>'
        self.assertIsNone(rejection_reason(html, self.hide('a > svg'), None, '', {}))

    def test_icon_only_link_needs_a_label_in_the_same_patch(self):
        html = '<a href="/" class="logo"><svg><path/></svg></a>'
        self.assertIsNotNone(rejection_reason(html, self.hide('a > svg'), None, '', {}))
        label = {'action': 'set_attribute', 'name': 'aria-label', 'value': 'PHP home', 'selector': '.logo'}
        self.assertIsNone(rejection_reason(html, self.hide('a > svg'), None, '', {}, operations=[self.hide('a > svg'), label]))

    def test_svg_text_and_content_outside_controls_stay_protected(self):
        soup = BeautifulSoup('<div><svg><text>Chart</text></svg></div><a href="/"><svg><text>Home</text></svg></a><p>Text</p>', 'html.parser')
        self.assertFalse(named_control_icon(soup, 'div > svg'))
        self.assertFalse(named_control_icon(soup, 'a > svg'))
        self.assertIsNotNone(rejection_reason(str(soup), self.hide('p'), None, '', {}))


if __name__ == '__main__':
    unittest.main()
