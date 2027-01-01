"""A replay whose blocks are stacked instead of side by side is not admitted."""
import unittest

from harness.replay_admission import compare, layout_changes


def evidence(*rows):
    return {'text': 'word ' * 30, 'controls': [], 'visible_images': 0, 'layout_version': 'block-columns-v1',
            'layout': [{'group': group, 'items': items, 'columns': columns} for group, items, columns in rows]}


class ReplayLayoutTests(unittest.TestCase):
    def test_stacked_cards_reject_a_source_replay_only(self):
        # tokeon.ru: four cards in a row replayed as one column.
        live, replay = evidence(('div.grid', 4, 4)), evidence(('div.grid', 4, 1))
        result = compare(live, replay, offscreen_tolerance=True)
        self.assertEqual((result['status'], result['reasons']), ('rejected', ['block_layout_changed']))
        self.assertEqual(result['metrics']['layout_changes'][0]['columns'], [4, 1])
        self.assertEqual(compare(live, replay)['status'], 'admitted')

    def test_other_differences_are_not_judged(self):
        live = evidence(('ul.cards', 6, 3), ('div.slides', 8, 8), ('p', 2, 1))
        self.assertEqual(layout_changes(live, live), [])
        self.assertEqual(layout_changes(live, evidence(('ul.cards', 6, 2), ('div.slides', 5, 1))), [])
        self.assertEqual(layout_changes({'text': ''}, live), [])  # acquired before this evidence existed


if __name__ == '__main__':
    unittest.main()
