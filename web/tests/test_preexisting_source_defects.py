"""Defects that the source page already had are not charged to its candidates (bookingcenter.com)."""
import unittest

from harness.candidate_admission import check
from harness.functional_regression import evaluate

URL = 'https://site.example/'
BROKEN = '<a href="http://&lt;a href=&quot;tel:+1-707&quot;&gt;+1-707&lt;/a&gt;">+1-707</a>'
PAGE = '<html><body><header><h1>Shop</h1></header><main><p>Hello</p>%s</main></body></html>'
VISIBLE = {'text': 'Shop Hello', 'visible_images': 0}


def traversal(stops, completed=False, trap=None):
    return {'visible': {}, 'keyboard_traversal': {'version': 'keyboard-traversal-v3', 'reached': stops, 'completed': completed,
                                                  'reached_count': len(stops), 'trap': trap}}


class PreexistingSourceDefectTests(unittest.TestCase):
    def test_a_malformed_source_destination_does_not_reject_the_candidate(self):
        result = check(PAGE % BROKEN, VISIBLE, URL, PAGE % BROKEN)
        self.assertNotIn('invalid_candidate_destination', result['reasons'])
        self.assertIn('preexisting_invalid_destination', result['warnings'])
        introduced = check(PAGE % BROKEN, VISIBLE, URL, PAGE % '<a href="/contact">+1-707</a>')
        self.assertIn('invalid_candidate_destination', introduced['reasons'])

    def test_truncated_traversals_of_a_cyclic_page_do_not_prove_a_loss(self):
        trap = {'first_index': 2, 'cycle_length': 8, 'key': 'A||Menu'}
        original = traversal([f'A||Link number {i}' for i in range(10)], trap=trap)
        shorter = traversal([f'A||Link number {i}' for i in range(5)], trap=trap)
        self.assertNotIn('keyboard_reach_loss', evaluate([original], shorter)['reasons'])
        # A complete candidate, or a complete original, is still compared.
        done = traversal([f'A||Link number {i}' for i in range(5)], completed=True)
        self.assertIn('keyboard_reach_loss', evaluate([original], done)['reasons'])
        whole = traversal([f'A||Link number {i}' for i in range(10)], completed=True)
        self.assertIn('keyboard_reach_loss', evaluate([whole], shorter)['reasons'])


if __name__ == '__main__':
    unittest.main()
