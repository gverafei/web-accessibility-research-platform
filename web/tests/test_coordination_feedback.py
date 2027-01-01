"""Grouping errors are settled from the selector of each operation; invalid graphs stay rejected."""
import copy
import json
import unittest
from unittest.mock import patch

from harness.controller import materialize
from remediation_interventions import VERSION, coordinated_plan


def proposal(count=3):
    return {
        'operations': [
            {'action': 'set_attribute', 'selector': f'#target{i}',
             'name': 'aria-label', 'value': f'Target {i}'} for i in range(count)],
        'root_causes': [
            {'id': f'cause{i}', 'selectors': [f'#target{i}'],
             'depends_on': [], 'operation_indexes': [(i + 1) % count]}
            for i in range(count)]}


class CoordinationFeedbackTests(unittest.TestCase):
    def test_shifted_assignments_follow_the_selector_of_each_operation(self):
        plan = proposal()
        original = copy.deepcopy(plan)
        ordered, evidence = coordinated_plan('', plan)
        for group in ordered['root_causes']:
            self.assertEqual([ordered['operations'][i]['selector'] for i in group['operation_indexes']], group['selectors'])
        self.assertEqual(len(evidence['corrected_assignments']), 3)
        self.assertEqual(plan, original)

    def test_missing_repeated_and_impossible_indexes_lose_no_operation(self):
        plan = proposal()
        plan['root_causes'][0]['operation_indexes'] = [0, 0, 1, 99]
        plan['root_causes'][1]['operation_indexes'] = []
        plan['root_causes'][2]['operation_indexes'] = []
        ordered, _ = coordinated_plan('', plan)
        self.assertEqual(sorted(i for group in ordered['root_causes'] for i in group['operation_indexes']), [0, 1, 2])
        self.assertEqual({op['selector'] for op in ordered['operations']}, {'#target0', '#target1', '#target2'})

    def test_an_uncovered_operation_becomes_its_own_cause_and_keeps_the_order(self):
        plan = proposal(2)
        plan['root_causes'] = [
            {'id': 'last', 'selectors': ['#target1'], 'depends_on': ['first'], 'operation_indexes': [1]},
            {'id': 'first', 'selectors': ['p[id="target0"]'], 'depends_on': [], 'operation_indexes': [0]}]
        ordered, evidence = coordinated_plan('', plan)
        self.assertEqual([op['selector'] for op in ordered['operations']], ['#target0', '#target1'])
        self.assertEqual(evidence['corrected_assignments'],
                         [{'operation_index': 0, 'stated': ['first'], 'assigned': 'operation-0'}])

    def test_an_operation_without_selector_is_rejected_before_applying(self):
        from harness.contracts import ContractError
        plan = proposal()
        del plan['operations'][1]['selector']
        with patch('harness.controller.apply_repair_plan') as apply:
            with self.assertRaises(ContractError):
                materialize('<p>Source</p>', json.dumps(plan), 3, 'https://example.test/', intervention_version=VERSION)
            apply.assert_not_called()

    def test_correctly_reindexed_plan_retains_dependency_order(self):
        plan = proposal()
        for i, group in enumerate(plan['root_causes']):
            group['operation_indexes'] = [i]
        plan['root_causes'][0]['depends_on'] = ['cause2']
        original = copy.deepcopy(plan)
        ordered, evidence = coordinated_plan('', plan)
        self.assertEqual(evidence['operation_order'], [1, 2, 0])
        self.assertEqual(ordered['operations'], [plan['operations'][i] for i in [1, 2, 0]])
        self.assertEqual(plan, original)

    def test_a_stale_selector_that_no_operation_uses_blocks_nothing(self):
        from remediation_approaches import constrain_plan
        from remediation_interventions import approach
        source = '<p id="target0">A</p><p id="target1">B</p>'
        plan = proposal(2)
        plan['root_causes'] = [{'id': 'names', 'selectors': ['#target0', '#target1', '#gone'],
                                'depends_on': [], 'operation_indexes': [0, 1]}]
        bounded, rejected = constrain_plan(source, plan, approach(3, VERSION), base_url='https://example.test/')
        self.assertFalse([item for item in rejected if 'unmatched selector' in item['reason']])
        plan['operations'][1]['selector'] = '#gone'
        _, rejected = constrain_plan(source, plan, approach(3, VERSION), base_url='https://example.test/')
        self.assertTrue([item for item in rejected if 'unmatched selector: #gone' in item['reason']])
