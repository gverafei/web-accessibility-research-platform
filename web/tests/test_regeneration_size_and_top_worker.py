"""P3/P4 withheld when the page does not fit; P4 uses only the strongest worker."""
import unittest

from harness.regeneration_size import estimate, MAX_CONTENT_TOKENS
from harness.selection import worker_ladder, suggested_policy

MANIFEST = {'workers': [{'id': 'light'}, {'id': 'high'}]}
ACTIONS = ['stop', 'P1:light', 'P1:high', 'P2:light', 'P2:high', 'P4:light', 'P4:high']


class RegenerationSizeTests(unittest.TestCase):
    def test_small_page_fits(self):
        self.assertTrue(estimate('<main><h1>Docs</h1><p>Short page.</p><a href="/a">A</a></main>')['fits'])

    def test_portal_does_not_fit(self):
        links = ''.join(f'<a href="https://news.example/article/{i}">新闻标题第{i}条内容摘要</a>' for i in range(600))
        result = estimate('<body>' + links + '</body>')
        self.assertGreater(result['estimated_content_tokens'], MAX_CONTENT_TOKENS)
        self.assertFalse(result['fits'])

    def test_suggestion_falls_back_to_p2_when_regeneration_does_not_fit(self):
        self.assertEqual(suggested_policy({'axe': 300})[0], 4)
        self.assertEqual(suggested_policy({'axe': 300, 'regeneration_fits': False})[0], 2)


class TopWorkerTests(unittest.TestCase):
    def test_p4_offers_only_the_strongest_worker(self):
        out = worker_ladder(MANIFEST, {'worker_id': 'light'}, ACTIONS)
        self.assertEqual(out, ['stop', 'P1:light', 'P2:light', 'P4:high'])

    def test_stalled_top_worker_retires_p4(self):
        out = worker_ladder(MANIFEST, {'worker_id': 'light'}, [a for a in ACTIONS if a != 'P4:high'])
        self.assertNotIn('P4:light', out)


if __name__ == '__main__':
    unittest.main()
