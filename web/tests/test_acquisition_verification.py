"""Interface verification during acquisition: option, outcome and failure policy."""
import unittest
from unittest.mock import MagicMock, patch

import jobs
from harness.providers import BudgetStop


class AcquisitionVerificationTests(unittest.TestCase):
    def call(self, verdict=None, error=None):
        cursor = MagicMock()
        cursor.fetchone.return_value = {'id': 7, 'url': 'https://example.org/'}
        item = {'status': 'completed', 'url': 'https://example.org/'}
        side = {'side_effect': error} if error else {'return_value': verdict}
        with patch('harness.acquisition_verification.run', **side), \
                patch.object(jobs, 'get_settings', return_value={}):
            jobs.verify_acquired_result(cursor, {'id': 1}, ['https://example.org/'], 7, item)
        return cursor, item

    def statements(self, cursor):
        return [' '.join(call.args[0].split()) for call in cursor.execute.call_args_list]

    def test_admitted_page_keeps_completed_status_and_records_verdict(self):
        cursor, item = self.call({'status': 'admitted', 'verification_id': 'v-1', 'rationale': 'ok'})
        self.assertEqual(item['status'], 'completed')
        self.assertTrue(any('acquisition_verification=%s' in sql for sql in self.statements(cursor)))
        self.assertFalse(any("status='failed'" in sql for sql in self.statements(cursor)))

    def test_rejected_page_becomes_failed_so_tranco_can_replace_it(self):
        cursor, item = self.call({'status': 'rejected', 'verification_id': 'v-2', 'rationale': 'missing duck'})
        self.assertEqual(item['status'], 'failed')
        self.assertIn('Interface verification', item['error'])
        self.assertTrue(any("status='failed'" in sql for sql in self.statements(cursor)))

    def test_review_required_is_not_admitted(self):
        cursor, item = self.call({'status': 'review_required', 'verification_id': 'v-3', 'rationale': 'unclear'})
        self.assertEqual(item['status'], 'failed')

    def test_budget_stop_leaves_page_unverified_not_failed(self):
        cursor, item = self.call(error=BudgetStop('limit'))
        self.assertEqual(item['status'], 'completed')
        self.assertTrue(any("acquisition_verification='unverified'" in sql for sql in self.statements(cursor)))

    def test_insert_acquisition_stores_the_switch(self):
        from workspace_pipeline import insert_acquisition
        cursor = MagicMock()
        settings = {'axe_standard': 'wcag22aa', 'viewport': '1920x1080', 'app_timezone': 'UTC'}
        insert_acquisition(cursor, 'T', ['https://example.org/'], dict(settings, verify_acquisitions=False), False, 'es', None)
        self.assertIs(cursor.execute.call_args.args[1][-4], False)
        self.assertIsNone(cursor.execute.call_args.args[1][-3])  # default verifier: Luna Decisions
        insert_acquisition(cursor, 'T', ['https://example.org/'], dict(settings, verification_model='typesafe/jev-1.13'), False, 'es', None)
        self.assertIs(cursor.execute.call_args.args[1][-4], True)
        self.assertEqual(cursor.execute.call_args.args[1][-3], 'typesafe/jev-1.13')
        self.assertEqual(cursor.execute.call_args.args[1][-1], '')
        insert_acquisition(cursor, 'T', ['https://example.org/'], dict(settings, browser_identity='declared'), False, 'es', None)
        self.assertEqual(cursor.execute.call_args.args[1][-1], 'declared')

    def test_blocked_pages_are_kept_only_when_asked(self):
        import json
        from workspace_pipeline import insert_acquisition
        settings = {'axe_standard': 'wcag22aa', 'viewport': '1920x1080', 'app_timezone': 'UTC'}
        calls = []
        for extra in ({}, {'keep_blocked_pages': False}, {'keep_blocked_pages': True}):
            cursor = MagicMock()
            cursor.lastrowid = 42
            self.assertEqual(insert_acquisition(cursor, 'T', ['https://example.org/'], dict(settings, **extra), False, 'es', None), 42)
            calls.append([call.args for call in cursor.execute.call_args_list])
        self.assertEqual(len(calls[0]), 1)
        self.assertEqual(calls[0], calls[1])
        self.assertEqual(calls[2][0], calls[0][0])  # same row and capture identity
        self.assertEqual((json.loads(calls[2][1][1][0]), calls[2][1][1][1]), ({'keep_blocked_pages': True}, 42))

    def test_a_kept_page_stays_failed_with_its_capture(self):
        item = {'url': 'https://example.org/', 'status': 'failed', 'error': 'Acquisition excluded: main-document HTTP 403.'}
        plain, kept = MagicMock(), MagicMock()
        jobs.store_result(plain, 1, item, None)
        jobs.store_result(kept, 1, dict(item, screenshot_path='/results/raw/a.jpg', source_snapshot_path='/results/raw/a.html',
                                        acquisition={'captured_url': 'https://example.org/', 'signals': ['blocked_page']}), None)
        self.assertFalse(any('screenshot_path' in sql for sql in self.statements(plain)))
        self.assertEqual(kept.execute.call_args_list[0], plain.execute.call_args_list[0])
        self.assertIn('failed', kept.execute.call_args_list[0].args[1])
        self.assertIn('/results/raw/a.jpg', kept.execute.call_args.args[1])


if __name__ == '__main__':
    unittest.main()
