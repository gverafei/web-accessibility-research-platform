"""Patches overwritten by page scripts are detected and retire P1/P2 in P5 (hostinger)."""
import unittest
from types import SimpleNamespace

from harness.patch_persistence import check, unreachable_findings
from harness.remediation_bridge import Bridge

SVG = '<a aria-label="home"><svg id="logo"></svg></a><img id="hero">'
OPS = [{'action': 'set_attribute', 'selector': '#logo', 'name': 'aria-hidden', 'value': 'true'},
       {'action': 'set_attribute', 'selector': '#hero', 'name': 'alt', 'value': 'Hero'}]


class PatchPersistenceTests(unittest.TestCase):
    def test_kept_patches_are_not_lost(self):
        dom = '<a><svg id="logo" aria-hidden="true"></svg></a><img id="hero" alt="Hero">'
        result = check(OPS, dom)
        self.assertEqual((result['checked'], result['lost'], result['systematic']), (2, 0, False))

    def test_patches_dropped_by_re_rendering_are_systematic(self):
        result = check(OPS, SVG)
        self.assertEqual((result['lost'], result['systematic']), (2, True))
        self.assertEqual(result['examples'][0]['name'], 'aria-hidden')

    def test_one_loss_out_of_four_is_not_systematic(self):
        ops = OPS + [{'action': 'set_attribute', 'selector': '#hero', 'name': 'title', 'value': 'x'},
                     {'action': 'set_attribute', 'selector': '#hero', 'name': 'role', 'value': 'img'}]
        dom = '<svg id="logo" aria-hidden="true"></svg><img id="hero" alt="Hero" role="img">'
        result = check(ops, dom)
        self.assertEqual((result['lost'], result['systematic']), (1, False))

    def test_non_attribute_operations_are_not_checked(self):
        self.assertIsNone(check([{'action': 'replace_subtree', 'selector': '#x'}], SVG))

    def bridge(self, level):
        bridge = Bridge.__new__(Bridge)
        bridge.state = {'regeneration_size': {'fits': True}}
        bridge.condition = {'level': level}
        bridge.manifest = {'workers': [{'id': 'light'}, {'id': 'high'}]}
        bridge.patch_persistence = check(OPS, SVG)
        return bridge

    def test_p5_retires_every_patch_route(self):
        bridge = self.bridge(6)
        bridge.retire_patch_routes()
        self.assertEqual(sorted(bridge.state['blocked_actions']),
                         ['P1:high', 'P1:light', 'P2:high', 'P2:light'])
        self.assertTrue(bridge.state['patch_persistence']['systematic'])
        self.assertTrue(bridge.state['regeneration_required'])

    def test_selector_cannot_stop_before_the_required_regeneration(self):
        import harness.selection as selection
        source = open(selection.__file__).read()
        self.assertIn("bool(state.get('regeneration_required'))", source)
        self.assertIn('must_continue = must_continue or regeneration_required', source)
        import inspect, harness.remediation_bridge as module
        source = inspect.getsource(module.Bridge)
        self.assertIn("self.state.pop('regeneration_required',None)", source)
        self.assertIn("if self.level>=4 and retained:", source)
        self.assertIn("if self.level>=4 and self.state.get('regeneration_required') and not recorded:", source)

    def test_more_regenerations_are_tried_while_only_the_original_is_available(self):
        bridge = self.bridge(6)
        bridge.state['incumbent'] = {'original': True}
        self.assertEqual(bridge.regeneration_limit(), 4)
        bridge.state['incumbent'] = {'original': False}
        self.assertEqual(bridge.regeneration_limit(), 2)

    def test_requirement_is_not_renewed_after_regenerations_were_measured(self):
        bridge = self.bridge(6)
        bridge.state['required_regenerations'] = 2
        bridge.retire_patch_routes()
        self.assertNotIn('regeneration_required', bridge.state)

    def test_findings_on_script_created_elements_are_unreachable(self):
        audit = {'failures': [{'id': 'link-name', 'nodes': [{'target': ['a.autoanchor']}, {'target': ['a.other']}]},
                              {'id': 'color-contrast', 'nodes': [{'target': ['#newsletter-iframe', 'input']}]}]}
        result = unreachable_findings(audit, '<h2>Title</h2>')
        self.assertEqual((result['targets'], result['missing'], result['systematic']), (2, 2, True))
        self.assertFalse(unreachable_findings(audit, '<a class="autoanchor">x</a><a class="other">y</a>')['systematic'])

    def test_positional_paths_are_not_evidence(self):
        audit = {'ibm_failures': [{'nodes': [{'target': ['html > body > div:nth-of-type(4) > main:nth-of-type(1) > ul:nth-of-type(1)']}]}]}
        self.assertIsNone(unreachable_findings(audit, '<div></div>'))

    def test_unreachable_findings_retire_patch_routes(self):
        bridge = self.bridge(6)
        bridge.patch_persistence = None
        bridge.unreachable = {'version': 'unreachable-findings-v1', 'targets': 4, 'missing': 4,
                              'examples': ['a.autoanchor'], 'systematic': True}
        bridge.retire_patch_routes()
        self.assertEqual(len(bridge.state['blocked_actions']), 4)
        self.assertEqual(bridge.state['patch_persistence']['cause'], 'findings_on_script_created_elements')

    def test_fixed_policy_records_the_loss_without_routes(self):
        bridge = self.bridge(3)
        bridge.retire_patch_routes()
        self.assertNotIn('blocked_actions', bridge.state)
        self.assertTrue(bridge.state['patch_persistence']['systematic'])

    def test_routes_stay_when_the_page_is_too_large_to_regenerate(self):
        # space.com: retiring P1/P2 with P3/P4 withheld by size left only stop.
        bridge = self.bridge(6)
        bridge.state['regeneration_size'] = {'fits': False}
        bridge.retire_patch_routes()
        self.assertNotIn('blocked_actions', bridge.state)
        self.assertEqual(bridge.state['patch_persistence']['routes_kept'], 'regeneration_does_not_fit')

    def test_script_added_attributes_do_not_make_a_finding_unreachable(self):
        # space.com: Axe names images through cmp-ltrk-idx, added by a tracking script.
        audit = {'failures': [{'nodes': [{'target': ['.article-link[cmp-ltrk-idx="%d"] > .image > img' % i]}]}
                              for i in (7, 10)]}
        source = '<a class="article-link"><div class="image"><img src="a.jpg"></div></a>'
        self.assertEqual(unreachable_findings(audit, source)['missing'], 0)

    def test_escaped_utility_classes_are_not_read_as_attributes(self):
        audit = {'failures': [{'nodes': [{'target': [r'.wrap[data-i="3"] > picture > .rounded-\[var\(--r\)\]']}]}]}
        source = '<div class="wrap"><picture><img class="rounded-[var(--r)]" src="a.jpg"></picture></div>'
        self.assertEqual(unreachable_findings(audit, source)['missing'], 0)




class HeadTagTests(unittest.TestCase):
    """gitee.com: Next.js rewrote a patched viewport meta; the interface patches were not lost."""

    def test_lost_head_patch_is_not_evidence(self):
        from harness.patch_persistence import check
        rendered = '<html><head><meta name="viewport" content="width=device-width"></head><body><p>x</p></body></html>'
        ops = [{'action': 'set_attribute', 'selector': 'meta[name="viewport"]', 'name': 'content', 'value': 'width=device-width, initial-scale=1'}]
        self.assertIsNone(check(ops, rendered))

    def test_lost_body_patch_still_counts(self):
        from harness.patch_persistence import check
        rendered = '<html><head><meta name="viewport" content="a"></head><body><svg class="logo"></svg></body></html>'
        ops = [{'action': 'set_attribute', 'selector': 'meta[name="viewport"]', 'name': 'content', 'value': 'b'},
               {'action': 'set_attribute', 'selector': 'svg.logo', 'name': 'aria-hidden', 'value': 'true'}]
        result = check(ops, rendered)
        self.assertEqual((result['checked'], result['lost'], result['systematic']), (1, 1, True))

    def test_positional_path_is_not_evidence(self):
        from harness.patch_persistence import check
        rendered = '<html><body><div><p>inserted</p><footer><a>x</a></footer></div></body></html>'
        ops = [{'action': 'set_attribute', 'selector': 'html > body > div:nth-of-type(1) > footer:nth-of-type(1) > a:nth-of-type(1)',
                'name': 'aria-hidden', 'value': 'true'}]
        self.assertIsNone(check(ops, rendered))

if __name__ == '__main__':
    unittest.main()
