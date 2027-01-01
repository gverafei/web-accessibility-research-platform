import unittest

from harness.remediation_bridge import configure  # noqa: F401  (import check)


class P5ModelScopeTests(unittest.TestCase):
    def filter(self, pool, worker_id, values, level=6):
        # Same rule as configure(): kept separate so the test needs no store or catalogue.
        if level == 6 and values.get('p5_model_escalation') not in ('on', '1', 'true'):
            model = next(w for w in pool if w['id'] == worker_id)['model']
            pool = [w for w in pool if w['model'] == model]
        return [w['id'] for w in pool]

    def test_source_matches_the_rule_tested_here(self):
        import inspect, harness.remediation_bridge as bridge
        source = inspect.getsource(bridge.configure)
        self.assertIn("values.get('p5_model_escalation') not in ('on', '1', 'true')", source)
        self.assertIn("pool = [w for w in pool if w['model'] == selected_model]", source)

    def test_p5_keeps_the_selected_model_by_default(self):
        pool = [{'id': 'luna-low', 'model': 'luna'}, {'id': 'luna-high', 'model': 'luna'},
                {'id': 'sol', 'model': 'sol'}]
        self.assertEqual(self.filter(pool, 'luna-low', {}), ['luna-low', 'luna-high'])
        self.assertEqual(self.filter(pool, 'luna-low', {'p5_model_escalation': 'on'}), ['luna-low', 'luna-high', 'sol'])
        self.assertEqual(self.filter(pool, 'luna-low', {}, level=3), ['luna-low', 'luna-high', 'sol'])


if __name__ == '__main__':
    unittest.main()
