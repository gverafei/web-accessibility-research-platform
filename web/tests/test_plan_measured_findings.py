import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))

from remediation_planner import component_candidates, validate_component_plan, with_measured_findings

SOURCE = ('<html><body><header id="top"><a href="/">Home</a></header>'
          '<main id="list"><button class="day">1</button><button class="day">2</button></main>'
          '<footer id="end"><p>Contact</p></footer></body></html>')


def finding(rule, *targets):
    return {'rule': rule, 'nodes': [{'target': [target]} for target in targets]}


class MeasuredFindingsTest(unittest.TestCase):
    def plan(self, *assignments):
        return validate_component_plan({'components': list(assignments)}, component_candidates(SOURCE), patch_only=True)

    def by_selector(self, plan, name):
        return next(item for item in plan if name in item['selector'])

    def test_an_omitted_component_with_findings_is_repaired(self):
        plan = with_measured_findings(self.plan(), [finding('target-size', 'button:nth-of-type(1)', 'button:nth-of-type(2)')], SOURCE)
        main = self.by_selector(plan, 'list')
        self.assertEqual(main['intervention'], 'repair')
        self.assertEqual(main['measured_findings'], ['target-size'])
        footer = self.by_selector(plan, 'end')
        self.assertEqual(footer['intervention'], 'preserve')
        self.assertNotIn('measured_findings', footer)

    def test_an_explicit_preserve_is_respected(self):
        ident = next(c['id'] for c in component_candidates(SOURCE) if 'list' in c['selector'])
        plan = self.plan({'id': ident, 'area': 'main', 'intervention': 'preserve', 'reason': 'Third-party widget.'})
        main = self.by_selector(with_measured_findings(plan, [finding('target-size', 'button')], SOURCE), 'list')
        self.assertEqual(main['intervention'], 'preserve')
        self.assertEqual(main['measured_findings'], ['target-size'])

    def test_rules_follow_the_current_measurement(self):
        plan = with_measured_findings(self.plan(), [finding('target-size', 'button')], SOURCE)
        self.assertNotIn('measured_findings', self.by_selector(with_measured_findings(plan, [], SOURCE), 'list'))

    def test_targets_that_cannot_be_located_are_ignored(self):
        evidence = [finding('x', 'a:::bad(', '#absent'), {'rule': 'y', 'nodes': [{'target': ['iframe', 'a']}, {}]}]
        self.assertTrue(all('measured_findings' not in item for item in with_measured_findings(self.plan(), evidence, SOURCE)))


if __name__ == '__main__':
    unittest.main()
