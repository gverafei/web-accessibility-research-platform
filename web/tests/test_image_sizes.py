"""Another size of a captured picture is served from the frozen copy, only when the run asks for it."""
import json
import tempfile
import unittest
from pathlib import Path

from harness.environment import Environment
from harness.image_sizes import requested, substitutions
from harness.store import Store

ORIGIN = 'https://news.example.org/'
CDN = 'https://img.example.org/cover.jpg?branch=main&width='
ORIGINAL = f'''<html><body><img src="{CDN}750&amp;crop=4:5,offset-x0" srcset="{CDN}320&amp;crop=4:5,offset-x0 320w, {CDN}750&amp;crop=4:5,offset-x0 750w">
<picture><source srcset="/pic-300x200.webp 1x, /pic-600x400.webp 2x"><img src="/pic-300x200.jpg"></picture></body></html>'''
CAPTURED = [CDN + '750&crop=4:5,offset-x0', ORIGIN + 'pic-600x400.webp']


def page(url):
    return f'<html><body><img alt="x" src="{url.replace("&", "&amp;")}"></body></html>'


def served(url, captured=CAPTURED):
    return [(row['served'], row['kind']) for row in substitutions(page(url), ORIGINAL, ORIGIN, captured)]


class SubstitutionTests(unittest.TestCase):
    def test_a_size_offered_by_the_page_is_declared(self):
        self.assertEqual(served(CDN + '320&crop=4:5,offset-x0'), [(CAPTURED[0], 'declared')])
        self.assertEqual(served('/pic-300x200.jpg'), [(CAPTURED[1], 'declared')])

    def test_a_size_written_by_the_model_is_altered(self):
        self.assertEqual(served(CDN + '600&crop=1:1'), [(CAPTURED[0], 'altered')])

    def test_a_different_picture_stays_missing(self):
        for url in ('https://img.example.org/other.jpg?branch=main&width=750', 'https://img.example.org/cover.jpg?branch=draft&width=750',
                    'https://cdn.example.org/cover.jpg?branch=main&width=750', '/pic-900x600.webp',
                    '/_next/image?url=%2Fb.png&w=640'):
            with self.subTest(url=url):
                self.assertEqual(served(url, CAPTURED + [ORIGIN + '_next/image?url=%2Fa.png&w=640']), [])

    def test_captured_addresses_are_left_alone(self):
        self.assertEqual(served(CAPTURED[0]), [])

    def test_the_same_crop_is_preferred_then_the_closest_sufficient_size(self):
        base = 'https://img.example.org/a.jpg?'
        captured = [base + q for q in ('width=2000&crop=1:1', 'width=800&crop=1:1', 'width=100&crop=1:1', 'width=640&crop=3:2')]
        self.assertEqual(served(base + 'width=640&crop=1:1', captured), [(captured[1], 'altered')])
        self.assertEqual(served(base + 'width=4000&crop=1:1', captured), [(captured[0], 'altered')])

    def test_pictures_are_read_from_images_sources_and_styles_but_not_video(self):
        html = ('<style>.a{background:url("/s.png")}</style><img src="/i.png" srcset="/i2.png 2x"><div style="background:url(/d.png)"></div>'
                '<video><source src="/v.mp4"></video><script src="/x.js"></script>')
        self.assertEqual(requested(html, ORIGIN), [ORIGIN + n for n in ('i.png', 'i2.png', 'd.png', 's.png')])


class ManifestTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = Store(Path(folder.name) / 'store')
        self.environment = Environment(self.store, results=Path(folder.name) / 'results')
        picture = self.store.blob(b'picture', 'resource', '', 'image/webp')
        asset = {'url': CAPTURED[0], 'mime': 'image/webp', 'sha256': picture['data']['sha256'], 'artifact_id': picture['id']}
        self.capture = {'id': 'capture', 'data': {'captured_url': ORIGIN, 'scope': 'frozen', 'assets': [asset],
                                                  'replay_source_id': self.store.blob(ORIGINAL, 'source', '', 'text/html')['id']}}
        self.candidate = page(CDN + '600&crop=1:1')

    def manifest(self, name, config):
        path, replay = self.environment.origin_manifest(self.capture, self.candidate, 'campaign', name, config)
        return Path(path).read_text(), replay

    def test_off_by_default_and_the_request_does_not_change(self):
        plain, replay = self.manifest('plain', {})
        self.assertEqual([a['url'] for a in json.loads(plain)['assets']], [CAPTURED[0]])
        self.assertNotIn('image_size_substitutions', replay)
        self.assertNotIn('image_size', plain)

    def test_on_redirects_to_the_captured_picture_and_records_it(self):
        chosen, replay = self.manifest('chosen', {'image_sizes': 'captured'})
        asset, = json.loads(chosen)['assets']  # no copy of the picture
        (hop,), = asset['additional_redirect_chains']
        self.assertEqual((hop['from'], hop['to'], hop['status']), (CDN + '600&crop=1:1', CAPTURED[0], 302))
        self.assertEqual([row['kind'] for row in replay['image_size_substitutions']['served']], ['altered'])

    def test_a_recorded_failure_of_that_address_is_kept(self):
        broken = self.store.blob(b'gone', 'resource', '', 'text/html')
        self.capture['data']['assets'].append({'url': CDN + '600&crop=1:1', 'mime': 'text/html', 'http_status': 404,
                                               'sha256': broken['data']['sha256'], 'artifact_id': broken['id']})
        chosen, replay = self.manifest('failure', {'image_sizes': 'captured'})
        self.assertEqual(len(json.loads(chosen)['assets']), 2)
        self.assertEqual(replay['image_size_substitutions']['served'], [])

    def test_a_recorded_redirect_of_that_address_is_kept(self):
        hop = {'from': CDN + '600&crop=1:1', 'to': CAPTURED[0], 'status': 301, 'headers': {}}
        self.capture['data']['assets'][0]['redirect_chain'] = [hop]
        chosen, replay = self.manifest('redirect', {'image_sizes': 'captured'})
        self.assertEqual(json.loads(chosen)['assets'][0]['additional_redirect_chains'], [])
        self.assertEqual(replay['image_size_substitutions']['served'], [])


if __name__ == '__main__':
    unittest.main()
