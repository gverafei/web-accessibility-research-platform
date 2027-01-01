import unittest

from remediation_patch_safety import rejection_reason

HIDE = {'action': 'set_attribute', 'selector': 'svg.i', 'name': 'aria-hidden', 'value': 'true'}


def reason(doc):
    return rejection_reason(doc, HIDE, {}, 'https://x.test/', '{}', operations=[HIDE])


class DecorativeSvgTest(unittest.TestCase):
    def test_icon_beside_visible_text_may_be_hidden(self):
        self.assertIsNone(reason('<div><span><svg class="i"><path/></svg> Play</span></div>'))

    def test_every_matched_icon_must_qualify(self):
        doc = ('<div><span><svg class="i"><path/></svg> Play</span></div>'
               '<div><div><div><div><svg class="i"><path/></svg></div></div></div></div>')
        self.assertIsNotNone(reason(doc))

    def test_svg_with_its_own_title_is_not_decorative(self):
        self.assertIsNotNone(reason('<p><svg class="i"><title>Chart of sales</title></svg> Sales</p>'))

    def test_lone_svg_is_not_decorative(self):
        self.assertIsNotNone(reason('<main><svg class="i"><path/></svg></main>'))

    def test_focusable_svg_is_not_decorative(self):
        self.assertIsNotNone(reason('<p><svg class="i" tabindex="0"><path/></svg> Menu</p>'))


    def test_a_mixed_selector_is_told_which_icons_fail_and_how_to_repair_them(self):
        # capitaloneshopping.com: icons of unnamed buttons blocked all the others.
        named = '<button aria-label="Close"><svg class="i"></svg></button>'
        doc = '<main>' + named * 3 + '<div><button class="vote"><svg class="i"></svg></button></div>' * 2 + '</main>'
        text = reason(doc)
        self.assertIn('2 of the 5 icons', text)
        self.assertIn('Hide the other 3', text)
        self.assertIn('<button class="vote">', text)
        self.assertNotIn('data-icon-probe', text)
        named_too = [HIDE, {'action': 'set_attribute', 'selector': 'button.vote', 'name': 'aria-label', 'value': 'Vote'}]
        self.assertIsNone(rejection_reason(doc, HIDE, {}, 'https://x.test/', '{}', operations=named_too))

    def test_other_concealment_keeps_the_general_reason(self):
        hide = dict(HIDE, selector='p')
        self.assertIn('cannot conceal', rejection_reason('<p>Text</p>', hide, {}, 'https://x.test/', '{}', operations=[hide]))


if __name__ == '__main__':
    unittest.main()
