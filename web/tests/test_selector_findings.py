import json
import unittest

from harness.remediation_bridge import SELECTOR_FINDING_EXAMPLES, selector_findings
from harness.dynamic_objectives import remaining_context


class SelectorFindingsTests(unittest.TestCase):
    def findings(self):
        markup = '<a href="javascript:;">' + 'x' * 3000 + '</a>'
        return {
            'assessment_id': 'a', 'taxonomy_failed': {'Semantic': 40}, 'unresolved_prior_finding_count': 300,
            'unresolved_prior_findings': [{'current_opportunity': None, 'prior_finding': {
                'type': 'image-alt', 'method': 'axe', 'impact': 'critical', 'context': {'element': {'tag': 'img', 'html': markup}}}}
                for _ in range(300)],
            'failed_opportunities': [{'type': 'link-text-mismatch', 'context': {'element': {'tag': 'a', 'text': 'Brand', 'html': markup}}}
                                     for _ in range(40)],
        }

    def test_selector_receives_counts_and_short_examples_only(self):
        bounded = selector_findings(self.findings())
        self.assertLess(len(json.dumps(bounded)), 4000)
        self.assertEqual(bounded['unresolved_prior_finding_count'], 300)
        self.assertEqual(bounded['unresolved_prior_findings_unmatched'], 300)
        self.assertEqual(bounded['unresolved_prior_findings_by_type'], {'image-alt': 300})
        self.assertEqual(bounded['failed_opportunities_by_type'], {'link-text-mismatch': 40})
        self.assertEqual(len(bounded['failed_opportunities']), SELECTOR_FINDING_EXAMPLES)
        self.assertNotIn('html', json.dumps(bounded))

    def test_remaining_work_is_still_detected(self):
        self.assertTrue(remaining_context({'contextual_findings': selector_findings(self.findings())}))
        self.assertFalse(remaining_context({'contextual_findings': selector_findings(
            {'unresolved_prior_findings': [], 'failed_opportunities': []})}))


if __name__ == '__main__':
    unittest.main()
