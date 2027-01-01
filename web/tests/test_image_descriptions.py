import hashlib
import io
import json
import unittest
from types import SimpleNamespace

from PIL import Image

from harness.image_descriptions import describe_unnamed, unnamed_images

PAGE = ('<img src="/banner.jpg"><img src="/named.png" alt="Logo"><img src="/deco.png" alt=""><img role="none" src="/n.png">'
        '<img src="data:image/gif;base64,x" data-src="/lazy.png"><img src="/banner.jpg"><img src="/vector.svg">')
FINDINGS = [{'rule': 'image-alt'}]
MODEL = {'model': 'openai/gpt-6-luna', 'vision': True, 'reasoning_effort': 'low'}


class Store:
    def __init__(self, blobs):
        self.blobs, self.records = blobs, {}

    def read_blob(self, ident):
        return self.blobs[ident]

    def get(self, ident):
        return self.records[ident]

    def append(self, kind, data, campaign, ident):
        self.records[ident] = {'id': ident, 'data': data}
        return self.records[ident]


class Providers:
    campaign, manifest = 'c', {}

    def __init__(self):
        self.calls = []

    def chat(self, run, account, key, model, prompt, image_parts=()):
        self.calls.append(image_parts)
        return json.dumps({'observed': True, 'description': 'Banner that reads "Advertise here".'})


def capture(blobs):
    mime = {'svg': 'image/svg+xml', 'png': 'image/png', 'jpg': 'image/jpeg'}
    return {'data': {'assets': [{'url': 'https://a.test/' + name, 'artifact_id': name, 'mime': mime[name[-3:]],
                                 'sha256': hashlib.sha256(body).hexdigest()} for name, body in blobs.items()]}}


class ImageDescriptionTests(unittest.TestCase):
    """adpost4u.com: the model refused, correctly, to invent the alternative of a banner it never saw."""

    def setUp(self):
        raster = io.BytesIO()
        Image.new('RGB', (8, 8), 'red').save(raster, 'PNG')
        self.blobs = {'banner.jpg': raster.getvalue(), 'named.png': raster.getvalue(), 'vector.svg': b'<svg/>'}
        self.store, self.providers = Store(self.blobs), Providers()

    def describe(self, findings=FINDINGS):
        return describe_unnamed(self.store, self.providers, 'r', capture(self.blobs), findings, PAGE, 'https://a.test/', MODEL)

    def test_only_images_without_a_declared_name_are_listed_once(self):
        self.assertEqual(unnamed_images(PAGE, 'https://a.test/'),
                         ['https://a.test/banner.jpg', 'https://a.test/lazy.png', 'https://a.test/vector.svg'])

    def test_the_captured_pixels_are_described_once_and_unreadable_images_omitted(self):
        result = self.describe()
        self.assertEqual(result['images'], [{'url': 'https://a.test/banner.jpg',
                                             'visible_content': 'Banner that reads "Advertise here".'}])
        self.assertEqual(self.describe(), result)
        self.assertEqual(len(self.providers.calls), 1)

    def test_nothing_is_paid_without_an_unnamed_image_finding(self):
        self.assertIsNone(self.describe([{'rule': 'color-contrast'}]))
        self.assertEqual(self.providers.calls, [])

    def test_the_bridge_adds_them_to_the_repair_context(self):
        from unittest.mock import patch
        from harness.remediation_bridge import Bridge
        bridge = SimpleNamespace(store=None, providers=None, rid='r', capture=None)
        with patch('harness.image_descriptions.describe_unnamed', return_value={'images': [1]}):
            value = Bridge.with_image_descriptions(bridge, '{"a": 1}', FINDINGS, PAGE, '')
        self.assertEqual(json.loads(value), {'a': 1, 'image_descriptions': {'images': [1]}})
        with patch('harness.image_descriptions.describe_unnamed', return_value=None):
            self.assertEqual(Bridge.with_image_descriptions(bridge, '{"a": 1}', [], PAGE, ''), '{"a": 1}')
