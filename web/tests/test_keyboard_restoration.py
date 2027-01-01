import unittest

from harness.functional_regression import distinct_stops, evaluate, inventory
from harness.candidate_repair_context import missing_keyboard_stops


def transport(stops):
    return {'keyboard_traversal': {'version': 'keyboard-traversal-v1', 'reached': stops,
                                   'reached_count': len(stops), 'trap': False}}


class KeyboardComparabilityTest(unittest.TestCase):
    def test_traversals_of_different_versions_are_not_compared(self):
        original = transport(['INPUT|number|1'] * 1 + [f'A||Item {i}' for i in range(5)])
        candidate = transport(['INPUT|number|Quantity'] + [f'A||Item {i}' for i in range(5)])
        candidate['keyboard_traversal']['version'] = 'keyboard-traversal-v3'
        self.assertNotIn('keyboard_reach_loss', evaluate([original], candidate)['reasons'])
        lost = transport(['INPUT|number|Quantity'])
        lost['keyboard_traversal']['version'] = 'keyboard-traversal-v3'
        result = evaluate([original], lost)
        self.assertEqual(result['details']['keyboard'], 'not_comparable: the original was traversed by another version')
        # The same version still rejects the loss.
        self.assertIn('keyboard_reach_loss', evaluate([original], transport(['INPUT|number|1']))['reasons'])

    def test_a_candidate_stopped_by_the_press_limit_after_more_stops_is_not_a_loss(self):
        original = transport([f'A||Item {i}' for i in range(10)])
        original['keyboard_traversal']['completed'] = True
        added = transport([f'A||Extra {i}' for i in range(10)] + [f'A||Item {i}' for i in range(2)])
        added['keyboard_traversal'].update(completed=False, presses=12, limit=12)
        self.assertNotIn('keyboard_reach_loss', evaluate([original], added)['reasons'])
        # Fewer stops than the original before the limit: the loss stands.
        fewer = transport([f'A||Item {i}' for i in range(2)])
        fewer['keyboard_traversal'].update(completed=False, presses=12, limit=12)
        self.assertIn('keyboard_reach_loss', evaluate([original], fewer)['reasons'])


class KeyboardRestorationTest(unittest.TestCase):
    def test_long_named_clones_count_once_short_names_stay_distinct(self):
        promo = 'A||Official discount on every product'
        stops = [promo, promo, promo, 'BUTTON||1', 'BUTTON||1', 'A||Read more', 'A||Read more']
        self.assertEqual(distinct_stops(stops), [promo, 'BUTTON||1', 'BUTTON||1', 'A||Read more', 'A||Read more'])
        self.assertEqual(inventory(stops)['distinct_stops'], 5)
        self.assertEqual(inventory(stops)['links'], 3)

    def test_dropping_carousel_clones_is_not_a_keyboard_loss(self):
        promo = 'A||Official discount on every product'
        original = [promo] * 3 + [f'A||Category {i}' for i in range(9)]
        candidate = [promo] + [f'A||Category {i}' for i in range(9)]
        result = evaluate([transport(original)], transport(candidate))
        self.assertNotIn('keyboard_reach_loss', result['reasons'])

    def test_copies_of_a_short_link_with_the_same_destination_count_once(self):
        strip = [('A||Acquisition', 'https://a.test/acquisition'), ('A||Onboarding', 'https://a.test/onboarding')]
        rest = [(f'A||Read more', f'https://a.test/{i}') for i in range(4)] + [('A||1', 'https://a.test/#'), ('A||2', None)] * 2
        original, candidate = strip * 7 + rest, strip + rest
        def observed(rows):
            value = transport([key for key, _ in rows])
            value['keyboard_traversal']['destinations'] = [url for _, url in rows]
            return value
        result = evaluate([observed(original)], observed(candidate))
        self.assertEqual(result['reasons'], [])
        self.assertEqual(result['details']['keyboard']['original_distinct_stops'], 10)
        # Losing the last reachable copy is still a loss.
        self.assertIn('keyboard_reach_loss', evaluate([observed(original)], observed(rest))['reasons'])

    def test_a_button_and_its_nested_link_are_one_task(self):
        pairs = [stop for i in range(5) for stop in (f'BUTTON||Plan {i}', f'A||Plan {i}')]
        self.assertEqual(distinct_stops(pairs), [f'A||Plan {i}' for i in range(5)])
        inverse = [stop for i in range(5) for stop in (f'A||Plan {i}', f'BUTTON|button|Plan {i}')]
        self.assertEqual(distinct_stops(inverse), [f'A||Plan {i}' for i in range(5)])
        result = evaluate([transport(pairs)], transport([f'A||Plan {i}' for i in range(5)]))
        self.assertEqual(result['reasons'], [])
        # The measured nesting decides when it was recorded, whatever the two names say.
        named = ['BUTTON|button|Explore the service at tool.test', 'A||tool.test', 'BUTTON||Buy', 'A||Buy']
        self.assertEqual(distinct_stops(named, None, [1]), ['A||tool.test', 'BUTTON||Buy', 'A||Buy'])
        original = transport(named[:2] + ['A||Contact', 'A||Help'])
        original['keyboard_traversal']['nested'] = [1]
        repaired = transport(['A||Explore the service at tool.test', 'A||Contact', 'A||Help'])
        self.assertEqual(evaluate([original], repaired)['reasons'], [])
        self.assertEqual(distinct_stops(['BUTTON||Open', 'A||Help', 'A||Open']), ['BUTTON||Open', 'A||Help', 'A||Open'])

    def test_lost_stops_are_listed_completely_with_their_source_destination(self):
        original = [f'A||Category {i}' for i in range(30)]
        result = evaluate([transport(original)], transport(original[:10]))
        self.assertIn('keyboard_reach_loss', result['reasons'])
        lost = result['details']['keyboard']['unreached']
        self.assertEqual(len(lost), 20)
        html = '<a href="/c/12">Category 12</a><a href="/c/13" title="Category 13"><img alt="x"></a>'
        stops = missing_keyboard_stops(lost, html, 'https://example.test/')
        by_name = {item['name']: item for item in stops}
        self.assertEqual(by_name['Category 12']['destination'], 'https://example.test/c/12')
        self.assertEqual(by_name['Category 13']['destination'], 'https://example.test/c/13')
        self.assertNotIn('destination', by_name['Category 14'])


    def test_restoration_insert_accepts_only_lost_source_destinations(self):
        from remediation_patch_safety import restoration_insert
        lost = ['https://example.test/c/1', 'https://example.test/c/2']
        ok = {'action': 'insert_after', 'selector': 'footer',
              'html': '<nav aria-label="Categories"><ul><li><a href="/c/1">One</a></li><li><a href="https://example.test/c/2">Two</a></li></ul></nav>'}
        self.assertTrue(restoration_insert(ok, lost, 'https://example.test/'))
        invented = dict(ok, html='<ul><li><a href="/c/9">Nine</a></li></ul>')
        self.assertFalse(restoration_insert(invented, lost, 'https://example.test/'))
        with_script = dict(ok, html='<ul><li><a href="/c/1" onclick="x()">One</a></li></ul>')
        self.assertFalse(restoration_insert(with_script, lost, 'https://example.test/'))
        with_image = dict(ok, html='<a href="/c/1"><img src="/x.png" alt="One"></a>')
        self.assertFalse(restoration_insert(with_image, lost, 'https://example.test/'))
        self.assertFalse(restoration_insert(ok, [], 'https://example.test/'))


if __name__ == '__main__':
    unittest.main()
