import unittest

from harness.selection import POLICY_LADDER, POLICY_PROFILE, REGENERATION_AXE_THRESHOLD, suggested_policy


class P5LadderTest(unittest.TestCase):
    def test_default_suggestion_is_p2(self):
        self.assertEqual(suggested_policy({'axe': 43})[0], 2)
        self.assertEqual(suggested_policy({})[0], 2)

    def test_more_than_one_hundred_axe_violations_suggest_p4(self):
        self.assertEqual(suggested_policy({'axe': REGENERATION_AXE_THRESHOLD + 1})[0], 4)
        self.assertEqual(suggested_policy({'axe': REGENERATION_AXE_THRESHOLD})[0], 2)

    def test_ladder_states_p2_includes_p1_and_p3_is_last(self):
        self.assertIn('include every P1 operation', POLICY_LADDER)
        self.assertIn('last resort', POLICY_LADDER)
        self.assertIn('last resort', POLICY_PROFILE[3]['use_when'])

    def test_every_policy_has_cost_and_risk(self):
        for level in (1, 2, 3, 4):
            self.assertTrue({'relative_cost', 'risk', 'use_when'} <= set(POLICY_PROFILE[level]))


if __name__ == '__main__':
    unittest.main()
