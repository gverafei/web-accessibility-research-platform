"""CSS repairs reach script-created elements; every other operation still needs the source."""
import unittest

from harness.patch_persistence import unreachable_findings
from remediation_approaches import constrain_plan
from remediation_interventions import VERSION, approach

SOURCE = '<html><body><div id="list"></div><p id="other">Other</p></body></html>'
RENDERED = ('<html><body><div id="list"><table><tr><td class="gray">12:00</td></tr></table></div>'
            '<p id="other">Other</p></body></html>')


def constrain(operation, rendered=RENDERED, selectors=None):
    plan = {'operations': [operation], 'root_causes': [
        {'id': 'cause', 'selectors': selectors or [operation['selector']], 'depends_on': [], 'operation_indexes': [0]}]}
    accepted, rejected = constrain_plan(SOURCE, plan, approach(3, VERSION), rendered=rendered)
    return accepted['operations'], [item['reason'] for item in rejected]


def css(selector, rule):
    return {'action': 'append_css', 'selector': selector, 'css': rule}


class RenderedCssScopeTests(unittest.TestCase):
    def test_rule_on_a_script_created_element_is_admitted(self):
        for anchor in ('#list', '#list .gray'):
            with self.subTest(anchor=anchor):
                accepted, rejected = constrain(css(anchor, '#list .gray { color: #595959; }'))
                self.assertEqual((len(accepted), rejected), (1, []))

    def test_without_rendered_evidence_the_rule_is_rejected_as_unmatched(self):
        accepted, rejected = constrain(css('#list', '#list .gray { color: #595959; }'), rendered=None)
        self.assertFalse(accepted)
        self.assertIn('unmatched selector', rejected[0])

    def test_selector_absent_from_both_documents_is_rejected(self):
        self.assertFalse(constrain(css('#list .absent', '#list .absent { color: #595959; }'))[0])

    def test_scope_and_property_limits_still_apply_on_the_rendered_page(self):
        self.assertIn('outside the declared component',
                      constrain(css('#list .gray', '#list .gray, #other { color: #595959; }'))[1][0])
        self.assertFalse(constrain(css('#list .gray', '#list .gray { display: none; }'))[0])

    def test_attribute_changes_still_need_the_editable_source(self):
        operation = {'action': 'set_attribute', 'selector': '#list .gray', 'name': 'aria-label', 'value': 'x'}
        self.assertFalse(constrain(operation)[0])


    def test_a_cause_may_mix_css_on_a_rendered_element_with_an_edit_of_the_source(self):
        plan = {'operations': [css('#list .gray', '#list .gray { color: #595959; }'),
                               {'action': 'set_attribute', 'selector': '#other', 'name': 'aria-label', 'value': 'Other'}],
                'root_causes': [{'id': 'cause', 'selectors': ['#list .gray', '#other'], 'depends_on': [],
                                 'operation_indexes': [0, 1]}]}
        accepted, rejected = constrain_plan(SOURCE, plan, approach(3, VERSION), rendered=RENDERED)
        self.assertEqual((len(accepted['operations']), rejected), (2, []))
        # A non-CSS edit on the rendered-only element still refuses the whole cause.
        plan['operations'][1] = {'action': 'set_attribute', 'selector': '#list .gray', 'name': 'title', 'value': 'x'}
        plan['root_causes'][0]['selectors'] = ['#list .gray']
        accepted, rejected = constrain_plan(SOURCE, plan, approach(3, VERSION), rendered=RENDERED)
        self.assertFalse(accepted['operations'])


class CssRepairableReachTests(unittest.TestCase):
    def audit(self, rule):
        return {'failures': [{'id': rule, 'nodes': [{'target': ['#list .gray']}]}]}

    def test_contrast_is_reachable_and_naming_is_not(self):
        self.assertFalse(unreachable_findings(self.audit('color-contrast'), SOURCE)['systematic'])
        self.assertTrue(unreachable_findings(self.audit('link-name'), SOURCE)['systematic'])

    def test_ibm_contrast_is_reachable(self):
        audit = {'ibm_failures': [{'rule': 'ibm:text_contrast_sufficient', 'nodes': [{'target': ['#list .gray']}]}]}
        self.assertFalse(unreachable_findings(audit, SOURCE)['systematic'])


if __name__ == '__main__':
    unittest.main()
