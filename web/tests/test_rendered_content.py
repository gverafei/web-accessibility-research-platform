"""Content kept in the document but no longer painted is a regression (sat.services #247)."""
import unittest

from harness.functional_regression import evaluate, feedback


def item(key, kind='text', visible=True, scale=1, opacity=1, size=20):
    return {'kind': kind, 'key': key, 'size': size, 'visible': visible,
            'scale': scale if visible else 0, 'opacity': opacity if visible else 0}


def page(*items):
    return {'visible': {}, 'rendered_content': {'status': 'completed', 'items': list(items)}}


TEXTS = ['Offers', 'Repairs at home', 'Service area', 'Call us'] + ['Paragraph %d' % n for n in range(30)]
ORIGINAL = page(*map(item, TEXTS), item('path', 'icon'))


def candidate(**changed):
    return page(*(item(text, **(changed if text in TEXTS[:4] else {})) for text in TEXTS), item('path', 'icon'))


class RenderedContentTests(unittest.TestCase):
    def test_hidden_shrunken_and_faded_sections_reject_and_explain(self):
        for change, values in (('hidden', {'visible': False}), ('shrunken', {'scale': .5}), ('faded', {'opacity': .1})):
            result = evaluate([ORIGINAL, ORIGINAL], candidate(**values))
            self.assertEqual(result['reasons'], ['rendered_content_lost'], change)
            self.assertEqual({i['change'] for i in result['details']['rendered_content']['items']}, {change})
            self.assertIn('Service area', feedback(result))
            self.assertIn('Remove those declarations', feedback(result))

    def test_an_intact_candidate_and_small_differences_are_admitted(self):
        for values in ({}, {'scale': .95}, {'opacity': .8}):
            self.assertEqual(evaluate([ORIGINAL], candidate(**values))['status'], 'admitted')

    def test_a_rotating_banner_is_not_a_loss(self):
        before = page(*map(item, TEXTS), *(item('Message %d' % n, visible=n < 4) for n in range(8)))
        after = page(*map(item, TEXTS), *(item('Message %d' % n, visible=n >= 4) for n in range(8)))
        self.assertEqual(evaluate([before], after)['status'], 'admitted')

    def test_what_one_replay_of_the_original_does_not_paint_is_not_required(self):
        self.assertEqual(evaluate([ORIGINAL, candidate(visible=False)], candidate(visible=False))['status'], 'admitted')

    def test_one_long_text_is_enough(self):
        before, after = page(item('Story', size=2000), item('Menu')), page(item('Story', visible=False), item('Menu'))
        self.assertEqual(evaluate([before], after)['reasons'], ['rendered_content_lost'])

    def test_content_absent_from_the_document_belongs_to_content_retention(self):
        self.assertEqual(evaluate([ORIGINAL], page(*map(item, TEXTS[10:])))['status'], 'admitted')

    def test_text_that_a_picture_newly_covers_rejects_and_explains(self):
        names = ['Lottery %d' % n for n in range(6)]
        shared = [{'text': 'Menu', 'picture': 'background:/hero.png', 'share': .9}]
        before = dict(page(*map(item, names + ['Menu'] + TEXTS * 3)))
        before['rendered_content'] = dict(before['rendered_content'], covered=shared)
        after = dict(page(*map(item, names + ['Menu'] + TEXTS * 3)))
        after['rendered_content'] = dict(after['rendered_content'], covered=shared + [
            {'text': name, 'picture': 'background:/wait.gif', 'share': .3} for name in names[:5]] + [
            {'text': names[5], 'picture': 'background:/wait.gif', 'share': .1}])
        result = evaluate([before], after)
        self.assertEqual(result['reasons'], ['rendered_content_lost'])
        covered = result['details']['rendered_content']['items']
        self.assertEqual([i['content'] for i in covered], names[:5])
        self.assertIn('inline-block', feedback(result))
        # Two names, or covers the original already had, are not a defect; nor is older evidence.
        after['rendered_content']['covered'] = shared + after['rendered_content']['covered'][1:3]
        self.assertEqual(evaluate([before], after)['status'], 'admitted')
        self.assertEqual(evaluate([ORIGINAL], after)['status'], 'admitted')

    def covering(self, covered, **extra):
        value = dict(page(*map(item, ['Name %d' % n for n in range(6)] + TEXTS * 3)))
        value['rendered_content'] = dict(value['rendered_content'], covered=covered, version='rendered-content-v3', **extra)
        return value

    def test_a_rewritten_text_under_its_own_picture_is_not_a_new_covering(self):
        before = self.covering([{'text': 'Name %d' % n, 'picture': 'background:/arrow.png', 'share': .9} for n in range(3)])
        # Link texts rewritten for 2.4.4: the arrow covers three texts in both.
        after = self.covering([{'text': 'Read about name %d' % n, 'picture': 'background:/arrow.png', 'share': .9}
                               for n in range(3)])
        self.assertEqual(evaluate([before], after)['status'], 'admitted')
        # Three more texts under the same picture are a new covering.
        after['rendered_content']['covered'] += [{'text': 'Name %d' % n, 'picture': 'background:/arrow.png', 'share': .5}
                                                 for n in range(3, 6)]
        result = evaluate([before], after)
        self.assertEqual(result['reasons'], ['rendered_content_lost'])
        self.assertEqual(len(result['details']['rendered_content']['items']), 3)

    def test_unmeasured_pictures_truncated_lists_and_other_versions_are_not_judged(self):
        new = [{'text': 'Name %d' % n, 'picture': 'background:/wait.gif', 'share': .4} for n in range(5)]
        before = self.covering([])
        self.assertEqual(evaluate([before], self.covering(new))['status'], 'rejected')
        self.assertEqual(evaluate([self.covering([], unmeasured=['background:/wait.gif'])], self.covering(new))['status'], 'admitted')
        self.assertEqual(evaluate([self.covering([], covered_truncated=True)], self.covering(new))['status'], 'admitted')
        older = self.covering([]); older['rendered_content']['version'] = 'rendered-content-v2'
        self.assertEqual(evaluate([older], self.covering(new))['status'], 'admitted')

    def test_audits_without_the_observation_are_judged_as_before(self):
        for before, after in (({'visible': {}}, ORIGINAL), (ORIGINAL, {'visible': {}}),
                              (ORIGINAL, {'visible': {}, 'rendered_content': {'status': 'failed', 'items': []}})):
            result = evaluate([before], after)
            self.assertEqual(result['status'], 'admitted')
            self.assertNotIn('rendered_content', result['details'])


if __name__ == '__main__':
    unittest.main()
