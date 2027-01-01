import unittest

from harness.html_tools import apply_repair_plan
from remediation_completion import proposed_operations, script_added_attributes, script_added_feedback

SOURCE = '<input id="search" type="text"><button id="menu" aria-expanded="false">Menu</button>'
RENDERED = SOURCE.replace('type="text"', 'type="text" aria-expanded="false"')


def remove(selector, name='aria-expanded'):
    return {'action': 'remove_attribute', 'selector': selector, 'name': name}


class ScriptAddedAttributeTests(unittest.TestCase):
    """hel.fi: the model removed six times an attribute only the rendered page has."""

    def test_the_model_is_told_that_the_attribute_is_not_in_the_source(self):
        found = script_added_attributes([remove('#search')], SOURCE, RENDERED)
        self.assertEqual(found, [{'selector': '#search', 'name': 'aria-expanded'}])
        self.assertIn('#search', script_added_feedback(found))
        self.assertIn('page script adds', script_added_feedback(found))

    def test_the_executor_reports_it_among_the_operations_without_effect(self):
        _, result = apply_repair_plan(SOURCE, {'operations': [remove('#search')]})
        self.assertEqual(result['applied'], [])
        found = script_added_attributes(proposed_operations(result), SOURCE, RENDERED)
        self.assertEqual([item['selector'] for item in found], ['#search'])

    def test_attributes_in_the_source_absent_everywhere_or_unmatched_are_not_reported(self):
        operations = [remove('#menu'), remove('#search', 'title'), remove('#missing'), remove('a['),
                      {'action': 'set_attribute', 'selector': '#search', 'name': 'title', 'value': 'x'}]
        self.assertEqual(script_added_attributes(operations, SOURCE, RENDERED), [])
        self.assertEqual(script_added_feedback([]), '')
