import unittest
from remediation_planner import validate_component_plan


class PatchPlanAreaMergeTests(unittest.TestCase):
    """Bbc.co.uk has one root component spanning all areas."""

    candidates = [{'id': 'c0', 'selector': 'body > div:nth-of-type(1)', 'source': '<div></div>', 'element': 'div',
                   'identity': '', 'text': '', 'images': 0, 'controls': 0}]

    def plan(self, second):
        first = {'id': 'c0', 'area': 'header', 'intervention': 'repair', 'depends_on': [], 'root_cause': 'Unnamed navigation', 'reason': 'Label nav'}
        return {'components': [first, {'id': 'c0', 'depends_on': [], 'root_cause': 'Unnamed icons', 'reason': 'Name icons', **second}]}

    def test_repairs_of_one_component_in_different_areas_merge(self):
        plan = validate_component_plan(self.plan({'area': 'main', 'intervention': 'repair'}), self.candidates, patch_only=True)
        owner = [item for item in plan if item['id'] == 'c0']
        self.assertEqual(len(owner), 1)
        self.assertEqual(owner[0]['area'], 'header')
        self.assertIn('Unnamed icons', owner[0]['root_cause'])

    def test_repair_and_preserve_still_conflict(self):
        with self.assertRaises(ValueError):
            validate_component_plan(self.plan({'area': 'main', 'intervention': 'preserve'}), self.candidates, patch_only=True)


if __name__ == '__main__':
    unittest.main()
