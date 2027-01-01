import threading
import time
import unittest
from contextlib import contextmanager
from unittest.mock import patch

from harness.environment import Environment, audit_slots


class FakeStore:
    def __init__(self):
        self.lock = threading.Lock()

    @contextmanager
    def capacity(self, ident, slots):
        with self.lock:
            yield


class CapacityWaitTests(unittest.TestCase):
    def test_time_waiting_for_another_runs_audit_is_reported_as_excluded(self):
        store = FakeStore()
        environment = Environment.__new__(Environment)
        environment.store, environment.audit_slots = store, 1
        excluded = []
        environment.wait_sink = excluded.append
        store.lock.acquire()
        threading.Timer(0.2, store.lock.release).start()
        with patch.object(Environment, '_post_snapshot_owned', return_value={'ok': True}):
            self.assertEqual(environment.post_snapshot({}, 'campaign', 'audit', '<html></html>'), {'ok': True})
        self.assertGreaterEqual(excluded[0], 0.15)
        self.assertAlmostEqual(environment.capacity_wait, excluded[0])

    def test_an_uncontended_audit_excludes_almost_nothing(self):
        environment = Environment.__new__(Environment)
        environment.store, environment.audit_slots = FakeStore(), 1
        with patch.object(Environment, '_post_snapshot_owned', return_value={}):
            environment.post_snapshot({}, 'campaign', 'audit', '')
        self.assertLess(environment.capacity_wait, 0.05)

    def test_the_machine_or_the_administrator_decide_how_many_audits_run_at_once(self):
        with patch.dict('os.environ', {'EVALUATOR_PARALLEL_AUDITS': '3'}):
            self.assertEqual(audit_slots(), 3)
        with patch.dict('os.environ', {'EVALUATOR_PARALLEL_AUDITS': ''}):
            for processors, expected in ((1, 1), (2, 1), (4, 2), (32, 4)):
                with patch('os.cpu_count', return_value=processors), patch('os.sysconf', side_effect=[4096, 32 * 2**30 // 4096]):
                    self.assertEqual(audit_slots(), expected)
            with patch('os.cpu_count', return_value=32), patch('os.sysconf', side_effect=[4096, 4 * 2**30 // 4096]):
                self.assertEqual(audit_slots(), 2, 'memory limits it as well')


if __name__ == '__main__':
    unittest.main()
