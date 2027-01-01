import base64
import io
import unittest

from PIL import Image

from harness.providers import fit_image, max_image_edge


def part(width, height):
    buffer = io.BytesIO()
    Image.new('RGB', (width, height), 'white').save(buffer, 'PNG')
    return {'type': 'image_url', 'image_url': {'url': 'data:image/png;base64,' + base64.b64encode(buffer.getvalue()).decode()}}


def size(value):
    return Image.open(io.BytesIO(base64.b64decode(value['image_url']['url'].split(',', 1)[1]))).size


class DecisionImageEdgeTests(unittest.TestCase):
    def test_only_models_with_a_limit_are_resized(self):
        self.assertEqual(max_image_edge('typesafe/jev-1.13'), 1568)
        self.assertIsNone(max_image_edge('openai/gpt-6-luna-decisions'))

    def test_long_edge_is_capped_proportionally(self):
        self.assertEqual(size(fit_image(part(1920, 1080), 1568)), (1568, 882))
        self.assertEqual(size(fit_image(part(1200, 2400), 1568)), (784, 1568))

    def test_small_images_are_untouched(self):
        original = part(1440, 1000)
        self.assertIs(fit_image(original, 1568), original)


if __name__ == '__main__':
    unittest.main()
