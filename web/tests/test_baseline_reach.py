"""P5 learns before the first proposal, or after two unmatched ones, that patches cannot reach the findings."""
import unittest
from unittest import mock

from harness.remediation_bridge import Bridge

AUDIT = {'failures': [{'nodes': [{'target': ['#auction-list tr:nth-child(%d) > td' % i]} for i in (1, 2, 3)]}]}


def bridge(level=6):
    b = Bridge.__new__(Bridge)
    b.state = {'regeneration_size': {'fits': True}}
    b.condition = {'level': level}
    b.manifest = {'workers': [{'id': 'light'}, {'id': 'high'}]}
    b.patch_persistence = None
    b.baseline = {'id': 'baseline-audit', 'data': AUDIT}
    b.original = '<html><body><div id="auction-list"></div></body></html>'
    b.store, b.cid, b.rid = None, 'campaign', 'sql-run-1'
    return b


class BaselineReachTests(unittest.TestCase):
    def test_findings_on_script_filled_elements_retire_patches_before_the_first_decision(self):
        # loobygamesonline.com: the measured cells exist only after a script fills the table.
        b = bridge()
        with mock.patch('harness.remediation_bridge.once') as once:
            b.baseline_reach()
        self.assertEqual(once.call_args.args[4], 'sql-run-1-baseline-unreachable')
        self.assertEqual(len(b.state['blocked_actions']), 4)
        self.assertTrue(b.state['regeneration_required'])
        with mock.patch('harness.remediation_bridge.once') as again:
            b.baseline_reach()
        again.assert_not_called()

    def test_reachable_findings_leave_patches_available(self):
        b = bridge()
        b.original = '<table id="auction-list"><tr><td>a</td></tr><tr><td>b</td></tr><tr><td>c</td></tr></table>'
        with mock.patch('harness.remediation_bridge.once'):
            b.baseline_reach()
        self.assertNotIn('blocked_actions', b.state)

    def test_fixed_policies_are_not_affected(self):
        b = bridge(level=3)
        b.baseline_reach()
        self.assertNotIn('baseline_reach', b.state)

    def test_two_unmatched_proposals_in_a_row_retire_patches(self):
        # 3ds.com: IBM reports positional paths, so only the proposals reveal the absence.
        b = bridge()
        b.record_unmatched_proposal(['p.ds-intro'], 1)
        self.assertNotIn('blocked_actions', b.state)
        b.record_unmatched_proposal(['.ds-intro', '#footer_tc_privacy'], 2)
        self.assertEqual(len(b.state['blocked_actions']), 4)

    def test_a_partly_matched_proposal_resets_the_streak(self):
        b = bridge()
        b.record_unmatched_proposal(['p.ds-intro'], 1)
        b.record_unmatched_proposal(['p.ds-intro'], 2)
        b.record_unmatched_proposal(['p.ds-intro'], 1)
        self.assertNotIn('blocked_actions', b.state)


if __name__ == '__main__':
    unittest.main()
