import unittest
from urllib.parse import urljoin as standard, urlsplit

from page_urls import urljoin


class PageUrlTests(unittest.TestCase):
    def test_valid_references_resolve_as_the_standard_does(self):
        for url in ('/a', '?q=1', '//cdn.test/a.png', 'https://[::1]/a', 'mailto:a@b.test', '#x', ''):
            self.assertEqual(urljoin('https://a.test/b/', url), standard('https://a.test/b/', url))

    def test_malformed_references_never_stop_the_page(self):
        for url in ('//[^/]+/a.png', 'https://x[1/a.png', 'https://a]b/c', '//\u2100.test/a'):
            with self.assertRaises(ValueError, msg=url):
                standard('https://a.test/', url)
            urlsplit(urljoin('https://a.test/', url))

    def test_the_inventory_survives_a_pattern_that_looks_like_an_image_url(self):
        from remediation_jobs import reconstruction_inventory
        source = '<html><body><img src="/ok.png"><script>var r="//[^/]+/photo.png";</script></body></html>'
        self.assertIn('https://a.test/ok.png', [i['url'] for i in reconstruction_inventory(source, 'https://a.test/')['images']])


if __name__ == '__main__':
    unittest.main()
