"""Evidence the repair model lacked on hostinger.com."""
import json
import tempfile
import unittest
from pathlib import Path

from harness.patch_persistence import feedback
from ibm_metrics import failure_evidence
from rendered_targets import annotate

RENDERED = '<body><div id="app"><span class="caption">Text</span></div></body>'


def context(selector, status='no_match'):
    return json.dumps({'selector_evidence': [{'selector': selector, 'status': status}]})


class RenderedTargetTests(unittest.TestCase):
    def test_script_created_target_is_offered_to_css(self):
        payload = json.loads(annotate(context('#app > span'), RENDERED))
        self.assertEqual(payload['selector_evidence'][0]['status'], 'rendered_only')
        self.assertIn('caption', payload['selector_evidence'][0]['rendered_html'])
        self.assertIn('append_css', payload['rendered_only_policy'])

    def test_absent_and_matched_targets_are_unchanged(self):
        for original in (context('#absent'), context('#app', 'matched')):
            self.assertEqual(annotate(original, RENDERED), original)
        self.assertEqual(annotate(context('#app'), ''), context('#app'))


class PersistenceFeedbackTests(unittest.TestCase):
    def test_discarded_attributes_are_named(self):
        text = feedback({'examples': [{'selector': '.logo > svg', 'name': 'aria-hidden'}]})
        self.assertIn('.logo > svg', text)
        self.assertIn('append_css', text)

    def test_unreachable_findings_and_kept_patches_say_nothing(self):
        for result in (None, {'examples': []}, {'examples': ['a.autoanchor'], 'systematic': True}):
            self.assertEqual(feedback(result), '')


class IbmColorTests(unittest.TestCase):
    def test_measured_colors_reach_the_evidence(self):
        item = {'ruleId': 'text_contrast_sufficient', 'value': ['VIOLATION', 'FAIL'], 'wcag': ['1.4.3 AA'],
                'message': 'Text contrast of 4.26', 'snippet': '<span>', 'path': {'dom': '/html[1]/body[1]/span[1]'}}
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'ibm.json'
            for style in ({'color': 'rgb(1, 2, 3)'}, None):
                path.write_text(json.dumps([item | ({'computed_style': style} if style else {})]))
                self.assertEqual(failure_evidence(str(path))[0]['nodes'][0].get('computed_style'), style)


if __name__ == '__main__':
    unittest.main()
