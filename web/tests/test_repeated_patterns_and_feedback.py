import unittest

from bs4 import BeautifulSoup

from evidence_patterns import summarize
from remediation_approaches import APPROACHES, BLOCKED_CAUSE, BLOCKED_COORDINATION, execution_feedback
from remediation_patch_safety import rejection_reason


class RepeatedPatternTests(unittest.TestCase):
    def test_every_pattern_is_a_selector_that_matches_its_instances(self):
        for classes in ('flex h-[26px] icons', 'md:w-1/2 hover:text-white', 'w-3.5 h-3.5', '2xl:p-4 a@b', 'icons ml-1'):
            html = ''.join(f'<div><svg class="{classes}"></svg>Label {n}</div>' for n in range(5))
            soup = BeautifulSoup(f'<main>{html}<svg class="other"></svg></main>', 'html.parser')
            nodes = soup.select('div > svg')
            pattern = summarize(nodes, lambda node: [], str)['repeated_patterns'][0]
            self.assertEqual(soup.select(pattern['pattern']), nodes, classes)
            self.assertEqual(pattern['count'], 5)

    def test_one_operation_with_the_pattern_hides_every_decorative_icon(self):
        html = '<main>' + '<div><svg class="flex h-[26px] icons"></svg>Feature</div>' * 120 + '</main>'
        nodes = BeautifulSoup(html, 'html.parser').select('svg')
        pattern = summarize(nodes, lambda node: [], str)['repeated_patterns'][0]['pattern']
        operation = {'action': 'set_attribute', 'selector': pattern, 'name': 'aria-hidden', 'value': 'true'}
        self.assertIsNone(rejection_reason(html, operation, APPROACHES[2], 'https://example.org/', None))


    def test_bare_tags_and_mixed_colors_use_the_selector_without_positions(self):
        def node(card, position, html, color):
            return {'target': [f'#column > .{card}.box:nth-child({position}) > {html.split()[0]}'], 'computed_style': {'color': color},
                    'html': '<p class="meta">' if html == '.meta x' else f'<{html}>'}
        nodes = [node(card, n, html, card) for card in ('orange', 'blue') for n in (1, 2, 3) for html in ('p', '.meta x')]
        patterns = summarize(nodes, lambda item: item['target'], lambda item: item['html'])['repeated_patterns']
        self.assertEqual({item['pattern']: item['count'] for item in patterns},
                         {f'.{card}.box > {end}': 3 for card in ('orange', 'blue') for end in ('p', '.meta')})

    def test_the_repair_loop_receives_the_instance_summary(self):
        import json, tempfile
        from remediation_jobs import axe_failure_evidence
        nodes = [{'target': [f'.card:nth-child({n}) > p'], 'html': '<p>'} for n in range(9)]
        with tempfile.NamedTemporaryFile('w', suffix='.json') as raw:
            json.dump({'violations': [{'id': 'color-contrast', 'nodes': nodes}]}, raw)
            raw.flush()
            evidence = axe_failure_evidence(raw.name)[0]
        self.assertEqual((len(evidence['nodes']), evidence['instances_total']), (4, 9))
        self.assertEqual(evidence['repeated_patterns'][0]['pattern'], '.card > p')


class ExecutionFeedbackTests(unittest.TestCase):
    def entry(self, selector, reason):
        return {'operation': {'action': 'append_css', 'selector': selector}, 'reason': reason}

    def test_valid_operations_dropped_with_a_rejected_one_are_requested_again(self):
        for collateral in (BLOCKED_CAUSE, BLOCKED_COORDINATION):
            text = execution_feedback([self.entry('.bad', 'CSS affects elements outside the declared component'),
                                       self.entry('.good', collateral)])
            rejected, valid = text.split('These operations were valid')
            self.assertIn('Do not repeat them', rejected)
            self.assertIn('.bad', rejected)
            self.assertNotIn('.good', rejected)
            self.assertIn('Send them again', valid)
            self.assertIn('.good', valid)
            self.assertNotIn('.bad', valid)

    def test_only_rejected_operations_or_none(self):
        self.assertNotIn('Send them again', execution_feedback([self.entry('.bad', 'invalid selector')]))
        self.assertEqual(execution_feedback([]), '')


if __name__ == '__main__':
    unittest.main()
