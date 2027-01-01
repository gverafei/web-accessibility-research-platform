"""Regenerated images keep the original srcset that acquisition froze (hostinger, run 92)."""
import unittest

from vera_regeneration import restore_responsive_sources

ORIGINAL = ('<!doctype html><html><body><img src="/a/public" srcset="/a/w=640 640w, /a/w=1280 1280w" '
            'sizes="100vw" alt=""><img src="/b.png"></body></html>')


class ResponsiveSourcesTests(unittest.TestCase):
    def test_dropped_srcset_and_sizes_are_restored(self):
        out = restore_responsive_sources('<!doctype html><html><body><img src="https://x.test/a/public" alt="A">'
                                         '</body></html>', ORIGINAL, 'https://x.test/')
        self.assertIn('srcset="/a/w=640 640w, /a/w=1280 1280w"', out)
        self.assertIn('sizes="100vw"', out)
        self.assertIn('alt="A"', out)
        self.assertTrue(out.lower().startswith('<!doctype html>'))

    def test_candidate_srcset_and_unmatched_images_are_left_alone(self):
        candidate = ('<!doctype html><html><body><img src="/a/public" srcset="/a/w=640 640w">'
                     '<img src="/b.png"><img src="/c.png"></body></html>')
        self.assertEqual(restore_responsive_sources(candidate, ORIGINAL, 'https://x.test/'), candidate)


    def test_a_slightly_altered_copied_url_is_restored(self):
        original = ('<html><body><img src="https://x.test/i/057e4a5c-4e10-4d02/public" alt="CNET">'
                    '<img src="https://x.test/i/99999999-0000-0000/public"></body></html>')
        out = restore_responsive_sources('<html><body><img src="https://x.test/i/057e4a5c-10e4-4d02/public" '
                                         'alt="CNET"></body></html>', original, 'https://x.test/')
        self.assertIn('057e4a5c-4e10-4d02/public', out)

    def test_a_new_image_url_is_not_rewritten(self):
        candidate = '<html><body><img src="https://x.test/i/completely-new-image.png"></body></html>'
        self.assertEqual(restore_responsive_sources(candidate, ORIGINAL, 'https://x.test/'), candidate)


if __name__ == '__main__':
    unittest.main()
