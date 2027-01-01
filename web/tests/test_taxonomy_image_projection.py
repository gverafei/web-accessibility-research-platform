"""Vision transport keeps originals and complete visual correspondence."""
import base64
import hashlib
import io
import math
import unittest
from PIL import Image, ImageDraw
from accessibility_taxonomy.image_projection import image_part
from harness.contracts import ContractError


def encode(image, format='PNG'):
    output = io.BytesIO()
    image.save(output, format=format)
    return output.getvalue()


class RasterProjectionTests(unittest.TestCase):
    def test_accepted_small_image_keeps_exact_bytes_and_cache_identity(self):
        body = encode(Image.new('RGBA', (600, 400), (20, 40, 60, 120)))
        part, projection = image_part(body, 'image/png')
        self.assertIsNone(projection)
        self.assertEqual(base64.b64decode(part['image_url']['url'].split(',', 1)[1]), body)

    def test_oversized_image_keeps_four_corners_and_complete_aspect_ratio(self):
        image = Image.new('RGB', (9000, 4000), 'white')
        draw = ImageDraw.Draw(image)
        for box, color in (((0, 0, 899, 899), 'red'), ((8100, 0, 8999, 899), 'green'),
                           ((0, 3100, 899, 3999), 'blue'), ((8100, 3100, 8999, 3999), 'yellow')):
            draw.rectangle(box, fill=color)
        body = encode(image)
        part, evidence = image_part(body, 'image/png')
        raw = base64.b64decode(part['image_url']['url'].split(',', 1)[1])
        output = Image.open(io.BytesIO(raw))
        self.assertLessEqual(math.ceil(output.width / 32) * math.ceil(output.height / 32), 4096)
        self.assertAlmostEqual(output.width / output.height, image.width / image.height, delta=.003)
        self.assertEqual([output.getpixel(point) for point in ((0, 0), (output.width-1, 0), (0, output.height-1), (output.width-1, output.height-1))],
                         [(255, 0, 0), (0, 128, 0), (0, 0, 255), (255, 255, 0)])
        self.assertEqual(evidence['source_sha256'], hashlib.sha256(body).hexdigest())
        self.assertEqual(evidence['projected_sha256'], hashlib.sha256(raw).hexdigest())
        self.assertEqual(evidence['source_dimensions'], [9000, 4000])
        self.assertEqual(image.size, (9000, 4000))

    def test_invalid_bytes_are_not_presented_as_verified_pixels(self):
        with self.assertRaises(ContractError):
            image_part(b'not a raster', 'image/png')

    def test_mislabelled_bytes_take_their_decoded_label(self):
        # coursera.org: the CDN negotiated another format than its Content-Type declared.
        body = encode(Image.new('RGB', (40, 30), 'navy'), 'JPEG')
        part, projection = image_part(body, 'image/png')
        self.assertIsNone(projection)
        self.assertEqual(part['image_url']['url'], 'data:image/jpeg;base64,' + base64.b64encode(body).decode())

    def test_formats_vision_judges_do_not_accept_are_transcoded_to_png(self):
        body = encode(Image.new('RGB', (40, 30), 'navy'), 'AVIF')
        part, projection = image_part(body, 'image/png')
        self.assertTrue(part['image_url']['url'].startswith('data:image/png;base64,iVBOR'))
        self.assertEqual((projection['source_format'], projection['projected_dimensions']), ('AVIF', [40, 30]))
        self.assertEqual(projection['source_sha256'], hashlib.sha256(body).hexdigest())

    def test_png_with_a_damaged_colour_profile_keeps_its_pixels(self):
        # one site: browsers show the logo; Pillow refuses the whole file.
        image = Image.new('RGB', (40, 30), 'navy')
        body = encode(image)
        damaged = body[:33] + b'\x00\x00\x00\x04iCCPabcd' + b'\x00\x00\x00\x00' + body[33:]
        part, projection = image_part(damaged, 'image/png')
        shown = Image.open(io.BytesIO(base64.b64decode(part['image_url']['url'].split(',', 1)[1])))
        self.assertEqual(shown.convert('RGB').tobytes(), image.tobytes())
        self.assertEqual(projection['source_sha256'], hashlib.sha256(damaged).hexdigest())

    def test_a_cut_file_goes_with_the_part_that_a_browser_draws(self):
        # one site serves a PNG without its last bytes; the provider answered HTTP 400.
        image = Image.effect_noise((200, 200), 80)
        body = encode(image)
        part, projection = image_part(body[:len(body) // 2], 'image/png')
        shown = Image.open(io.BytesIO(base64.b64decode(part['image_url']['url'].split(',', 1)[1])))
        shown.load()
        self.assertEqual(shown.size, (200, 200))
        self.assertEqual(shown.crop((0, 0, 200, 50)).tobytes(), image.crop((0, 0, 200, 50)).tobytes())
        self.assertIsNotNone(projection)
