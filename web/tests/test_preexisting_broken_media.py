import unittest

from harness.candidate_admission import check
from harness.candidate_repair_context import functional_evidence

URL, SOURCE = 'https://example.org/', '<main><p>News</p><video></video></main>'


def visible(media=0, images=0):
    return {'text': 'News', 'visible_images': 3, 'broken_media': media, 'broken_images': images,
            'broken_image_urls': ['a.png'] * images, 'media_descriptors': [{'state': 'broken'}] * media}


class PreexistingBrokenMediaTests(unittest.TestCase):
    """interia.pl: four players were already broken in the replay of the original."""

    def test_broken_in_the_original_is_a_warning_and_is_not_sent_to_the_model(self):
        result = check(SOURCE, visible(4, 1), URL, SOURCE, visible(4, 1))
        self.assertEqual((result['status'], result['reasons']), ('admitted', []))
        self.assertIn('preexisting_broken_visible_media', result['warnings'])
        audit = {'id': 'a', 'data': {'raw_result': {'transport': {'visible': visible(4, 1)}}}}
        evidence = functional_evidence(audit, dict(result, audit_id='a'))
        self.assertEqual((evidence['broken_media_descriptors'], evidence['broken_image_urls']), ([], []))

    def test_more_broken_than_the_original_is_a_defect(self):
        result = check(SOURCE, visible(5, 2), URL, SOURCE, visible(4, 1))
        self.assertEqual(result['reasons'], ['broken_visible_resources', 'broken_visible_media'])

    def test_without_the_original_every_broken_resource_counts(self):
        self.assertEqual(check(SOURCE, visible(1), URL, SOURCE)['reasons'], ['broken_visible_media'])
