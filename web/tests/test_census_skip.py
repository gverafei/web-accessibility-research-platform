import unittest

from harness.remediation_bridge import Bridge


class CensusSkipTests(unittest.TestCase):
    """A candidate that another measurement already excludes does not pay the contextual census."""

    def reasons(self, after, functional=None):
        bridge = Bridge.__new__(Bridge)
        bridge.baseline = {'data': {'axe': 5, 'lighthouse': 90, 'ibm': 7}}
        bridge.audit_record = {'data': {'axe': 5, 'lighthouse': 90, 'ibm': 7, **after}}
        bridge.functional = {'status': functional} if functional else None
        return bridge.rejected_before_census()

    def test_a_worse_count_or_a_lost_function_skips_it(self):
        self.assertEqual(self.reasons({'axe': 2, 'ibm': 9}), ['IBM'])
        self.assertEqual(self.reasons({'axe': 2, 'ibm': None}), ['IBM'])
        self.assertEqual(self.reasons({'axe': 2}, 'rejected'), ['functional regression'])

    def test_an_eligible_or_tied_candidate_is_still_measured(self):
        self.assertEqual(self.reasons({'axe': 2}, 'passed'), [])
        self.assertEqual(self.reasons({}), [])


if __name__ == '__main__':
    unittest.main()
