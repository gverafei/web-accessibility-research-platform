"""The Python freezer and the evaluator share one combined resource budget (space.com)."""
import re
import unittest
from pathlib import Path

from harness.environment import MANIFEST_BYTES, TOTAL_RESOURCE_BYTES

LIMITS = Path('/evaluator/evidence_limits.js')


class ResourceBudgetParityTests(unittest.TestCase):
    @unittest.skipUnless(LIMITS.exists(), 'evaluator sources not mounted')
    def test_python_budget_matches_the_evaluator(self):
        value = re.search(r'TOTAL_RESOURCE_BYTES=(\d+)', LIMITS.read_text()).group(1)
        self.assertEqual(TOTAL_RESOURCE_BYTES, int(value))

    def test_the_manifest_limit_matches_and_holds_the_whole_budget_in_base64(self):
        factors = re.search(r'MANIFEST_BYTES=(\d+)\*(\d+)\*(\d+)', LIMITS.read_text()).groups()
        self.assertEqual(MANIFEST_BYTES, int(factors[0]) * int(factors[1]) * int(factors[2]))
        self.assertGreater(MANIFEST_BYTES, TOTAL_RESOURCE_BYTES * 4 / 3)

    def test_the_client_waits_longer_than_the_evaluator_may_take(self):
        from harness.environment import EVALUATION_TIMEOUT_SECONDS
        source = (LIMITS.parent / 'origin_snapshot.js').read_text()
        limit = int(re.search(r'PROCESS_TIMEOUT_MS=(\d+)', source).group(1)) / 1000
        self.assertGreaterEqual(EVALUATION_TIMEOUT_SECONDS, limit + 30)


if __name__ == '__main__':
    unittest.main()
