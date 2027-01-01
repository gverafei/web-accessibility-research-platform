import json
import unittest

from bs4 import BeautifulSoup

from coordinated_role_validation import VERSION
from harness.controller import materialize
from remediation_interventions import VERSION as INTERVENTION_VERSION
from remediation_patch_context import repair_context

BUTTON = '<button class="button big" data-cta="trial">\n<a class="go" href="/themes" data-option="club">Browse Themes</a>\n</button>'
LINK = '<a class="button big go" data-cta="trial" data-option="club" href="https://example.org/themes">Browse Themes</a>'


class NestedLinkReplacementTests(unittest.TestCase):
    def apply(self, component, html, selector='main > *'):
        source = f'<html lang="en"><head><title>T</title></head><body><main>{component}</main></body></html>'
        context = repair_context(source, [{'nodes': [{'target': [selector]}]}], [])
        plan = {'operations': [{'action': 'replace_element', 'selector': selector, 'html': html}],
                'root_causes': [{'id': 'nested', 'selectors': [selector], 'depends_on': [], 'operation_indexes': [0]}]}
        return materialize(source, json.dumps(plan), 3, 'https://example.org/', intervention_version=INTERVENTION_VERSION,
                           patch_context=context, validation_version=VERSION)

    def test_one_equivalent_link_replaces_either_nesting(self):
        inverse = ('<a class="go" href="/themes" data-option="club"><button class="button big" data-cta="trial">'
                   'Browse Themes</button></a>')
        for component in (BUTTON, inverse):
            page, result = self.apply(component, LINK)
            self.assertEqual(len(result['applied']), 1, result)
            self.assertIsNone(BeautifulSoup(page, 'html.parser').button)

    def test_words_and_icons_around_the_link_belong_to_the_same_task(self):
        component = ('<button type="button"><svg viewBox="0 0 9 9"><path d="M0 0"/></svg><span>Explore the service at '
                     '<a href="https://tool.test/">tool.test</a></span></button>')
        link = ('<a href="https://tool.test/"><svg aria-hidden="true" viewBox="0 0 9 9"><path d="M0 0"/></svg>'
                '<span>Explore the service at tool.test</span></a>')
        _, result = self.apply(component, link)
        self.assertEqual(len(result['applied']), 1, result)
        _, result = self.apply(component, '<a href="https://tool.test/">tool.test</a>')
        self.assertIn('text', result['rejected'][0]['reason'])

    def test_a_link_that_loses_something_is_rejected_with_what_to_keep(self):
        for html, word in ((LINK.replace('/themes', '/other'), 'destination'), (LINK.replace('Browse ', ''), 'text'),
                           (LINK.replace('button big go', 'go'), 'classes'), (LINK.replace(' data-cta="trial"', ''), 'data'),
                           (LINK.replace('<a ', '<a onclick="x()" '), 'attributes')):
            _, result = self.apply(BUTTON, html)
            self.assertFalse(result['applied'], html)
            self.assertIn(word, result['rejected'][0]['reason'])

    def test_a_button_with_its_own_task_stays(self):
        for component in (BUTTON.replace('<button ', '<button aria-expanded="false" '),
                          BUTTON.replace('<button ', '<button onclick="x()" '), BUTTON.replace('</button>', '<p>More</p></button>')):
            _, result = self.apply(component, LINK)
            self.assertFalse(result['applied'], component)
        _, result = self.apply(f'<form action="/s">{BUTTON}</form>', LINK, 'main button')
        self.assertFalse(result['applied'])

    def test_the_new_link_keeps_the_measured_box_of_the_button(self):
        from harness.html_tools import apply_repair_plan
        from remediation_nested_link import with_appearance
        source = f'<html><head><title>T</title></head><body>{BUTTON}</body></html>'
        audit = {'replay': {'diagnostics': {'nested_controls': {'items': [
            {'href': 'https://example.org/themes', 'text': 'Browse Themes',
             'style': {'background-color': 'rgb(1, 2, 3)', 'padding-top': '4px', 'bad': 'x} body {'}}]}}}}
        plan = {'operations': [
            {'action': 'append_css', 'selector': '.big', 'css': '.big { color: #111; }', 'appearance': {'color': 'red'}},
            {'action': 'replace_element', 'selector': 'button', 'html': LINK}]}
        page, _ = apply_repair_plan(source, with_appearance(source, plan, audit, 'https://example.org/'))
        soup = BeautifulSoup(page, 'html.parser')
        styles = [node.get_text() for node in soup.select('style')]
        self.assertEqual(len(styles), 2)
        self.assertIn('background-color: rgb(1, 2, 3); padding-top: 4px;', styles[0])
        self.assertNotIn('body', styles[0])
        self.assertIn('#111', styles[1])
        self.assertIn(f'[data-warp-link="{soup.a["data-warp-link"]}"]', styles[0])

    def test_without_a_measurement_nothing_is_invented(self):
        from remediation_nested_link import with_appearance
        plan = {'operations': [{'action': 'replace_element', 'selector': 'button', 'html': LINK, 'appearance': {'color': 'red'}}]}
        self.assertNotIn('appearance', with_appearance(BUTTON, plan, {}, 'https://example.org/')['operations'][0])


if __name__ == '__main__':
    unittest.main()
