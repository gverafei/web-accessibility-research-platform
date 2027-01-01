"""Regenerated portals cannot pass the keyboard and content safeguards by substitution (taobao #89)."""
import unittest
from pathlib import Path

from harness.functional_regression import keyboard_unreached


class KeyboardMatchingTests(unittest.TestCase):
    def test_new_links_do_not_cover_different_original_links(self):
        original = [f'A||Product {i}' for i in range(10)]
        candidate = [f'A||Category {i}' for i in range(10)]
        self.assertEqual(len(keyboard_unreached(original, candidate)), 10)

    def test_unnamed_control_may_gain_a_name(self):
        self.assertEqual(keyboard_unreached(['BUTTON|button|'], ['BUTTON|button|Show password']), [])

    def test_extended_name_still_matches(self):
        self.assertEqual(keyboard_unreached(['A||Read more'], ['A||Read more about the budget']), [])

    def test_dropped_hidden_prefix_still_matches(self):
        self.assertEqual(keyboard_unreached(["A||Audio: The Documentary Podcast - Gaza's children under ceasefire"],
                                            ["A||The Documentary Podcast Gaza's children under ceasefire"]), [])

    def test_generic_rename_is_a_loss(self):
        self.assertEqual(keyboard_unreached(['A||Learn about messaging'], ['A||Learn more']), ['A||Learn about messaging'])

    def test_a_button_is_the_same_control_with_or_without_its_type(self):
        self.assertEqual(keyboard_unreached(['BUTTON||Search', 'INPUT|submit|Send', 'INPUT||City'],
                                            ['BUTTON|submit|Search', 'BUTTON|button|Send', 'INPUT|text|City']), [])
        self.assertEqual(keyboard_unreached(['BUTTON||Search'], ['A||Search']), ['BUTTON||Search'])

    def test_other_kind_does_not_match(self):
        self.assertEqual(keyboard_unreached(['BUTTON|button|'], ['A||Home']), ['BUTTON|button|'])


class RetentionSafeguardTests(unittest.TestCase):
    def test_low_content_retention_is_never_retained(self):
        source = (Path(__file__).resolve().parents[1] / 'app' / 'remediation_jobs.py').read_text()
        self.assertIn('if not content_kept:\n                        is_best=False', source)
        self.assertNotIn('dynamic_images_percent"]>=85\n            content_kept', source)
        kept = source.split('content_kept=', 1)[1].split('\n', 1)[0]
        self.assertNotIn('dynamic', kept)
        self.assertIn('do not summarize', source)



class NativeReplacementTests(unittest.TestCase):
    """tp-link.com/mx: images used as menu links became real links and still counted as lost."""

    def unreached(self, original, candidate):
        from harness.functional_regression import keyboard_unreached
        return keyboard_unreached(original, candidate)

    def test_a_generic_control_made_a_link_or_a_button_is_reached(self):
        self.assertEqual(self.unreached(['IMG||Soporte', 'SPAN||next banner'], ['A||Soporte', 'BUTTON||next banner']), [])

    def test_a_native_control_is_not_replaced_by_another_kind(self):
        self.assertEqual(self.unreached(['BUTTON||Soporte'], ['A||Soporte']), ['BUTTON||Soporte'])

    def test_a_nameless_or_different_control_is_still_missing(self):
        self.assertEqual(self.unreached(['SPAN||', 'IMG||Soporte'], ['A||Comunidad']), ['SPAN||', 'IMG||Soporte'])

    def test_one_link_replaces_one_control(self):
        self.assertEqual(len(self.unreached(['IMG||Soporte', 'SPAN||Soporte'], ['A||Soporte'])), 1)



class MenuReplacementTests(unittest.TestCase):
    """samsung.com/mx: a menu button is not lost when Tab reaches every address of its menu."""
    PAGE = ('<nav><ul><li><button aria-expanded="false">Shop</button><div><a href="/phones">Phones</a><a href="/tv/">TV</a></div></li></ul></nav>'
            '<div class="carousel"><button>Next</button><a href="/one">One</a><a href="/two">Two</a></div>'
            '<div><button role="tab" aria-controls="p">Latest</button></div><div id="p"><a href="/one">One</a><a href="/two">Two</a></div>'
            '<header><button aria-haspopup="dialog">Tips</button> <a href="/one">One</a></header>')
    ALL = ['https://example.org/' + path for path in ('phones', 'tv', 'one', 'two')]

    def replaced(self, key, destinations):
        from harness.functional_regression import menus_as_links
        return menus_as_links([key], self.PAGE, 'https://example.org/', destinations)

    def test_every_address_as_a_direct_link_replaces_the_button(self):
        self.assertEqual(self.replaced('BUTTON||Shop', self.ALL), ['BUTTON||Shop'])

    def test_one_missing_address_keeps_the_loss(self):
        self.assertEqual(self.replaced('BUTTON||Shop', self.ALL[:1]), [])
        self.assertEqual(self.replaced('BUTTON||Shop', [None]), [])

    def test_carousels_tabs_and_single_links_are_not_menus(self):
        for key in ('BUTTON||Next', 'BUTTON||Latest', 'BUTTON||Tips'):
            self.assertEqual(self.replaced(key, self.ALL), [], key)

    def verdict(self, reached, destinations):
        from harness.functional_regression import evaluate

        def transport(stops, addresses):
            return {'visible': {}, 'keyboard_traversal': {
                'version': 'keyboard-traversal-v3', 'reached': stops, 'destinations': addresses, 'nested': [],
                'reached_count': len(stops), 'completed': True, 'trap': None}}
        original = transport(['BUTTON||Shop', 'A||One', 'A||Two'], [None, *self.ALL[2:]])
        return evaluate([original], transport(reached, destinations), original_document=self.PAGE, base='https://example.org/')

    def test_the_verdict_uses_it_and_records_it(self):
        accepted = self.verdict(['A||Phones', 'A||TV', 'A||One', 'A||Two'], self.ALL)
        self.assertEqual((accepted['status'], accepted['details']['keyboard']['menus_as_links']), ('admitted', ['BUTTON||Shop']))
        rejected = self.verdict(['A||One', 'A||Two'], self.ALL[2:])
        self.assertEqual((rejected['reasons'], rejected['details']['keyboard']['unreached']), (['keyboard_reach_loss'], ['BUTTON||Shop']))


class RepeatedTextTests(unittest.TestCase):
    MENU = '<ul><li>Phones and tablets</li><li>Televisions</li></ul>'

    def kept(self, original, candidate):
        from harness.html_tools import content_retention
        return content_retention(original, candidate)['text_percent']

    def test_a_removed_copy_is_not_lost_text(self):
        self.assertEqual(self.kept(self.MENU + '<p>Welcome</p>' + self.MENU, '<p>Welcome</p>' + self.MENU), 100.0)

    def test_lost_distinct_text_still_counts(self):
        self.assertEqual(self.kept(self.MENU + '<p>Welcome</p>' + self.MENU, self.MENU + self.MENU), 80.0)

    def test_an_unchanged_page_keeps_everything(self):
        self.assertEqual(self.kept(self.MENU * 3, self.MENU * 3), 100.0)


if __name__ == '__main__':
    unittest.main()
