"""Elements that page scripts rename are repaired in the source (sat.services)."""
import json
import unittest

from bs4 import BeautifulSoup

from harness.patch_persistence import unreachable_findings
from rendered_targets import annotate
from source_counterparts import counterpart

KEY = 0x2a
ADDRESS = 'info@example.com'
PROTECTED = '/cdn-cgi/l/email-protection#' + bytes([KEY, *(byte ^ KEY for byte in ADDRESS.encode())]).hex()


def page(state, address, extra='', second='tel:100'):
    return (f'<body><div class="blurb_0 blurb">{extra}<div class="picture {state}"><a href="{second}"><span class="icon"></span></a></div></div>'
            f'<div class="blurb_1 blurb"><div class="picture {state}"><a href="{address}"><span class="icon"></span></a></div></div></body>')


SOURCE = page('is_waiting', PROTECTED)
RENDERED = page('had_animation', 'mailto:' + ADDRESS)
PHONE, EMAIL = '.picture.had_animation > a[href="tel:100"]', f'.picture.had_animation > a[href$="mailto:{ADDRESS}"]'


def audit(*selectors):
    return {'failures': [{'id': 'link-name', 'nodes': [{'target': [selector]} for selector in selectors]}]}


def found(selector, rendered=RENDERED, source=SOURCE):
    live, editable = BeautifulSoup(rendered, 'html.parser'), BeautifulSoup(source, 'html.parser')
    return counterpart(live.select_one(selector), live, editable)


class CounterpartTests(unittest.TestCase):
    def test_renamed_classes_and_decoded_addresses_lead_to_their_source_element(self):
        for selector, href in ((PHONE, 'tel:100'), (EMAIL, PROTECTED)):
            with self.subTest(selector=selector):
                source_selector, element = found(selector)
                self.assertEqual(element['href'], href)
                self.assertEqual([item['href'] for item in BeautifulSoup(SOURCE, 'html.parser').select(source_selector)], [href])

    def test_any_doubt_gives_no_counterpart(self):
        self.assertIsNone(found(PHONE, rendered=page('had_animation', 'mailto:' + ADDRESS, extra='<div></div>')))
        self.assertIsNone(found(PHONE, source=page('is_waiting', PROTECTED, second='tel:200')))
        self.assertIsNone(found(PHONE, source=SOURCE.replace('<span class="icon"></span>', 'Call us')))
        self.assertIsNone(found(PHONE, source=SOURCE.replace('blurb_0', 'blurb_1')))

    def test_an_identifier_drawn_at_random_on_each_load_is_the_same_element(self):
        slider = '<body><div class="shelf"><section id="slider-items-{}"><a href="/p/1">Vitamin C</a></section></div></body>'
        live = BeautifulSoup(slider.format('xorkcz6'), 'html.parser')
        selector, element = counterpart(live.select_one('#slider-items-xorkcz6'), live,
                                        BeautifulSoup(slider.format('nfwj2mj'), 'html.parser'))
        self.assertEqual((selector, element['id']), ('.shelf > section:nth-of-type(1)', 'slider-items-nfwj2mj'))
        # A different prefix, length or a word without digits is another element.
        for other in ('slider-promo-nfwj2mj', 'slider-items-nfwj2m', 'slider-items-banner'):
            with self.subTest(other=other):
                source = BeautifulSoup(slider.replace('slider-items-{}', other), 'html.parser')
                self.assertIsNone(counterpart(live.select_one('#slider-items-xorkcz6'), live, source))

    def test_the_model_receives_the_source_selector(self):
        context = json.dumps({'selector_evidence': [{'selector': EMAIL, 'status': 'no_match'}]})
        payload = json.loads(annotate(context, RENDERED, SOURCE))
        item = payload['selector_evidence'][0]
        self.assertEqual(item['status'], 'renamed_at_runtime')
        self.assertEqual(len(BeautifulSoup(SOURCE, 'html.parser').select(item['source_selectors'][0])), 1)
        self.assertIn('renamed_at_runtime_policy', payload)
        self.assertNotIn('rendered_only_policy', payload)

    def test_elements_that_scripts_create_stay_out_of_reach(self):
        created = RENDERED.replace('</body>', '<p class="notice"><a class="close" href="#"></a></p></body>')
        context = json.dumps({'selector_evidence': [{'selector': 'a.close', 'status': 'no_match'}]})
        self.assertEqual(json.loads(annotate(context, created, SOURCE))['selector_evidence'][0]['status'], 'rendered_only')
        self.assertTrue(unreachable_findings(audit('a.close'), SOURCE, created)['systematic'])

    def test_renamed_elements_do_not_retire_the_patch_policies(self):
        self.assertTrue(unreachable_findings(audit(PHONE, EMAIL), SOURCE)['systematic'])
        result = unreachable_findings(audit(PHONE, EMAIL), SOURCE, RENDERED)
        self.assertEqual((result['missing'], result['systematic']), (0, False))


if __name__ == '__main__':
    unittest.main()
