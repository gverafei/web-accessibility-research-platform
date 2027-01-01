import unittest

from remediation_approaches import APPROACHES
from remediation_patch_safety import rejection_reason


class InlineStyleReasonTests(unittest.TestCase):
    """tokeon.ru: the model repeated style rewrites when the reason did not name append_css."""

    def test_reason_names_the_permitted_operation(self):
        document = '<html><body><a href="/x" style="color:#999">x</a></body></html>'
        reason = rejection_reason(document, {'action': 'set_attribute', 'selector': 'a', 'name': 'style',
                                             'value': 'color:#111'}, None, 'https://example.org/', {})
        self.assertIn('append_css', reason)
        self.assertIn('protected', reason)

    def test_at_sign_inside_quoted_selector_is_not_an_at_rule(self):
        document = '<html><body><div id="c"><a href="mailto:info@example.org">Mail</a></div></body></html>'
        selector = 'a[href$="mailto:info@example.org"]'
        css = selector + ' { color: #1a1a1a !important; }'
        self.assertIsNone(rejection_reason(document, {'action': 'append_css', 'selector': selector, 'css': css},
                                           APPROACHES[2], 'https://example.org/', {}))
        self.assertIsNotNone(rejection_reason(document, {'action': 'append_css', 'selector': '#c',
                                                         'css': '@import url(x.css); #c a { color: #111; }'},
                                              APPROACHES[2], 'https://example.org/', {}))


if __name__ == '__main__':
    unittest.main()
