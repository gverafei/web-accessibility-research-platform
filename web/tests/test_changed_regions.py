"""Changed regions between the original replay and a candidate, on pages drawn with Pillow."""
import io
import json
import unittest

from PIL import Image, ImageDraw, ImageFont

from harness import changed_regions
from harness import interface_verifier as mx

FONT = ImageFont.load_default(size=15)
NAMES = ['Lottery %s %d' % (city, n) for n in range(4) for city in ('Hue', 'Ca Mau', 'Phu Yen', 'Da Lat', 'Ha Noi')]


def page(shift=0, icon_over=(), faded=(), header=True, clamped=False, slide=0):
    """Three 1920 x 1080 views of a list page; returns their JPEG bytes. Clamped: the page is 2,600 px
    (plus the shift) tall and, as browsers do, the last view is scrolled only to the bottom, so it
    repeats part of the previous one; the views come as (bytes, recorded scroll y)."""
    height = 2600 + shift if clamped else 3240
    image = Image.new('RGB', (1920, 3240), 'white')
    draw = ImageDraw.Draw(image)
    for number, name in enumerate(NAMES):
        y = 200 + shift + number * 48
        draw.rectangle((600, y - 8, 1300, y + 32), outline=(200, 200, 200))
        draw.text((620, y), name, fill=(235, 235, 235) if number in faded else (20, 20, 20), font=FONT)
        # Its status icon, beside the name or, when damaged, on it.
        x = 650 if number in icon_over else 1200
        draw.ellipse((x, y + 2, x + 14, y + 16), fill=(30, 30, 30))
        draw.ellipse((x + 18, y + 2, x + 32, y + 16), fill=(150, 150, 150))
    for block in range(6):
        y = 1400 + shift + block * 280
        draw.rectangle((600, y, 1300, y + 200), outline=(120, 120, 120))
        draw.text((620, y + 20), 'Section %d of the results page' % block, fill=(20, 20, 20), font=FONT)
    # A carousel whose slide depends on when the page was loaded.
    y = 1400 + shift + 2 * 280
    for n in range(4):
        x = 700 + n * 140 + slide * 37 % 140
        draw.rectangle((x, y + 60, x + 100, y + 180), fill=((60 * (n + slide)) % 255, 90, 160))
        draw.text((x + 10, y + 100), 'Offer %d' % (n + slide), fill='white', font=FONT)
    segments = []
    tops = (0, 1080, height - 1080) if clamped else (0, 1080, 2160)
    for top in tops:
        frame = image.crop((0, top, 1920, top + 1080))
        if header:  # a fixed bar painted on top of every segment
            ImageDraw.Draw(frame).rectangle((0, 0, 1920, 60), fill=(180, 20, 20))
            ImageDraw.Draw(frame).text((620, 20), 'MENU  RESULTS  STATISTICS  HELP', fill='white', font=FONT)
        buffer = io.BytesIO()
        frame.save(buffer, 'JPEG', quality=90)
        segments.append((buffer.getvalue(), top) if clamped else buffer.getvalue())
    return segments


class ChangedRegionTests(unittest.TestCase):
    def test_a_last_view_clamped_to_the_bottom_is_placed_where_it_was_taken(self):
        # Stacked, the repeated rows of the last view would look like a seam of overlapping text, at a
        # different height in each page because their lengths differ.
        self.assertEqual(changed_regions.find(page(clamped=True), page(shift=36, clamped=True))[0], [])
        regions, _, _ = changed_regions.find(page(clamped=True), page(shift=36, icon_over=(2, 3, 4), clamped=True))
        self.assertTrue(any(r['box'][0] < 700 and r['box'][1] <= 400 for r in regions), regions)
        # Each row of the page appears once, where it is: section 5's box starts at 2,800 px, beyond the
        # 2,600 px page, and section 4's at 2,520 px, which stacking would also repeat 640 px lower.
        image, placed = changed_regions._stitch(page(clamped=True))
        self.assertEqual(image.height, 2600)
        self.assertEqual([top for top, _, _ in placed], [0, 1080, 1520])
        dark = [y for y in range(2450, 2600) if image.getpixel((1200, y))[0] < 160]
        self.assertTrue(dark and all(abs(y - 2520) <= 2 for y in dark), dark)

    def test_an_identical_or_shifted_page_has_no_changed_region(self):
        self.assertEqual(changed_regions.find(page(), page())[0], [])
        self.assertEqual(changed_regions.find(page(), page(shift=36))[0], [])

    def test_icons_over_names_and_faded_text_are_found_where_they_are(self):
        for damage in ({'icon_over': (2, 3, 4)}, {'faded': (5, 6, 7)}):
            with self.subTest(damage=damage):
                regions, reference, candidate = changed_regions.find(page(), page(shift=36, **damage))
                first = min(damage.values())[0]
                names = [r for r in regions if r['box'][0] < 700 and r['box'][1] - 48 <= 200 + 36 + first * 48 <= r['box'][3] + 48]
                self.assertEqual(len(names), 1, regions)
                # The matched original region accounts for the shift.
                self.assertAlmostEqual(names[0]['reference_shift'], -36, delta=8)
                original, repaired = (Image.open(io.BytesIO(b)) for b in changed_regions.crops(names[0], reference, candidate))
                self.assertEqual(original.size, repaired.size)


class Store:
    def __init__(self, blobs):
        self.blobs = blobs

    def get(self, ident):
        return {'id': ident, 'data': {'media_type': 'image/jpeg'}}

    def read_blob(self, ident):
        return self.blobs[ident]


class Providers:
    def __init__(self, focus):
        self.focus, self.calls = focus, []

    def decisions(self, run, role, key, state, questions, *, model, image_parts, image_labels):
        self.calls.append({'key': key, 'images': len(image_parts), 'labels': image_labels})
        if ':focus' in key:
            return {'introduced_rendering_defect': {'type': 'choice', 'choice': self.focus[0],
                                                    'probabilities': [{'value': 'material_defect', 'probability': self.focus[1]},
                                                                      {'value': 'none', 'probability': 1 - self.focus[1]}]}}
        return {q['name']: {'type': 'choice', 'choice': 'meets', 'probabilities': []} for q in questions}


def verify(candidate, focus=('none', 0.1), category='patched'):
    segments = lambda prefix, images: [{'artifact_id': prefix + str(i), 'x': 0, 'y': i * 1080, 'width': 1920, 'height': 1080}
                                       for i in range(len(images))]
    original = page()
    blobs = {**{'r%d' % i: b for i, b in enumerate(original)}, **{'p%d' % i: b for i, b in enumerate(original)},
             **{'t%d' % i: b for i, b in enumerate(candidate)},
             'target': json.dumps({'segments': segments('t', candidate)}).encode(),
             'replay': json.dumps({'segments': segments('p', original)}).encode()}
    providers = Providers(focus)
    result = mx.verify_interface(Store(blobs), providers, 'run', 'check',
                                 {'data': {'screenshot_segments': {'segments': segments('r', original), 'complete': True}}},
                                 {'data': {'artifacts': {'segments': 'target'}}}, category, {'model': 'decisions'},
                                 original_audit={'data': {'artifacts': {'segments': 'replay'}}})
    return result, providers


class DynamicRegionTests(unittest.TestCase):
    def test_what_changes_between_two_replays_of_the_original_is_left_out(self):
        candidate = page(shift=36, icon_over=(2, 3, 4), slide=2)
        carousel = lambda regions: [r for r in regions if 1950 <= r['box'][1] <= 2200 and r['box'][0] >= 640]
        damage = lambda regions: [r for r in regions if r['box'][0] < 700 and r['box'][1] <= 450]
        alone, _, _ = changed_regions.find(page(), candidate)
        self.assertTrue(carousel(alone), alone)
        both, _, _ = changed_regions.find(page(), candidate, page(slide=1))
        self.assertEqual(carousel(both), [], both)
        self.assertTrue(damage(both), both)


class PublishedMethodTests(unittest.TestCase):
    def test_the_published_verification_never_asks_about_changed_regions(self):
        result, providers = verify(page(icon_over=(2, 3, 4)), focus=('material_defect', 0.99))
        self.assertFalse([c for c in providers.calls if ':focus' in c['key']])
        self.assertEqual(result['version'], 'interface-verification-v4')
        self.assertEqual(result['status'], 'admitted')


if __name__ == '__main__':
    unittest.main()
