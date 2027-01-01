import unittest

from harness.candidate_admission import check

URL = 'https://example.org/'
VISIBLE = {'text': 'Page', 'visible_images': 1}
SOURCE = '<main><a href="#manage-cookies">Manage cookies</a><a href="#top">Top</a><p id="top">x</p></main>'


class PreexistingLocalTargetTests(unittest.TestCase):
    def test_target_already_broken_in_source_is_a_warning(self):
        result = check(SOURCE, VISIBLE, URL, reference_source=SOURCE)
        self.assertEqual(result['status'], 'admitted')
        self.assertIn('preexisting_unresolved_local_target', result['warnings'])
        self.assertEqual(result['metrics']['unresolved_local_targets'], [])
        self.assertEqual(result['metrics']['preexisting_unresolved_local_targets'],
                         [{'element': 'a', 'target': '#manage-cookies'}])

    def test_target_broken_by_the_candidate_is_rejected(self):
        candidate = SOURCE.replace('<p id="top">x</p>', '<p>x</p>')
        result = check(candidate, VISIBLE, URL, reference_source=SOURCE)
        self.assertEqual(result['status'], 'rejected')
        self.assertIn('unresolved_local_control_target', result['reasons'])
        self.assertEqual(result['metrics']['unresolved_local_targets'], [{'element': 'a', 'target': '#top'}])

    def test_without_reference_every_unresolved_target_rejects(self):
        result = check(SOURCE, VISIBLE, URL)
        self.assertIn('unresolved_local_control_target', result['reasons'])


if __name__ == '__main__':
    unittest.main()
