import unittest
from unittest.mock import MagicMock, patch

import routes.remediation as remediation


class PurgeQueueTests(unittest.TestCase):
    def test_a_bulk_deletion_is_purged_in_one_batch(self):
        store = MagicMock()
        with patch('harness.store.Store', return_value=store), patch('time.sleep'):
            for run_id in (1, 2, 3):
                remediation.queue_harness_purge(run_id, MagicMock())
            worker = remediation._PURGE_WORKER
            worker.join(5)
        self.assertIsNone(remediation._PURGE_WORKER)
        purged = [run for call in store.purge_runs.call_args_list for run in call.args[0]]
        self.assertEqual(sorted(purged), ['sql-run-1', 'sql-run-2', 'sql-run-3'])

    def test_the_result_folders_are_cleaned_inside_the_application(self):
        from flask import Flask, current_app
        app, seen = Flask('purge-test'), []
        with patch('harness.store.Store', return_value=MagicMock()), patch('time.sleep'), \
                patch.object(remediation, 'remove_unreferenced_audit_outputs', lambda: seen.append(current_app.name)):
            remediation.queue_harness_purge(9, MagicMock(), app)
            worker = remediation._PURGE_WORKER
            if worker: worker.join(5)
        self.assertEqual(seen, ['purge-test'])


if __name__ == '__main__':
    unittest.main()
