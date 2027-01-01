import os
import tempfile
import time
import unittest

from harness.store import Store


class PurgeRunTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.TemporaryDirectory()
        self.store = Store(self.root.name)

    def tearDown(self):
        self.root.cleanup()

    def age(self, record):
        path = os.path.join(self.root.name, 'blobs', record['data']['sha256'] if 'data' in record else self.store.get(record['id'])['data']['sha256'])
        os.utime(path, (time.time() - 7200, time.time() - 7200))

    def test_removes_the_run_campaign_but_keeps_cited_records_and_shared_blobs(self):
        old = self.store.append('run', {'n': 1}, 'campaign-a', 'sql-run-7')
        self.store.append('decision', {'n': 2}, 'campaign-a', 'sql-run-7-decision-0')
        cited = self.store.append('taxonomy_assessment', {'n': 3}, 'campaign-a', 'taxonomy-supplement-abcdef0123456789')
        private = self.store.blob('only in the deleted run', 'html', 'campaign-a')
        shared_a = self.store.blob('shared html', 'html', 'campaign-a')
        self.store.append('run', {'n': 4}, 'campaign-b', 'sql-run-8')
        self.store.append('attempt', {'assessment_id': cited['id']}, 'campaign-b', 'sql-run-8-attempt-0')
        self.store.blob('shared html', 'html', 'campaign-b')
        for record in (private, shared_a):
            self.age(record)
        summary = self.store.purge_run('sql-run-7')
        self.assertEqual(summary['kept_referenced'], 1)
        self.assertEqual(summary['blobs'], 1)
        with self.assertRaises(Exception):
            self.store.get(old['id'])
        self.assertEqual(self.store.get(cited['id'])['data']['n'], 3)
        self.assertEqual(self.store.get('sql-run-8')['data']['n'], 4)
        self.assertEqual(len(os.listdir(os.path.join(self.root.name, 'blobs'))), 1)

    def test_text_with_half_an_emoji_is_stored_as_a_browser_writes_it(self):
        self.assertEqual(self.store.read_blob(self.store.blob('a \ud83e... b', 'rendered_html')['id']).decode(), 'a \ufffd... b')
        self.assertEqual(self.store.read_blob(self.store.blob('a 🧠 ñ', 'rendered_html')['id']).decode(), 'a 🧠 ñ')

    def test_recent_blobs_survive_while_their_record_may_be_pending(self):
        self.store.append('run', {}, 'campaign-a', 'sql-run-7')
        self.store.blob('fresh', 'html', 'campaign-a')
        self.assertEqual(self.store.purge_run('sql-run-7')['blobs'], 0)

    def test_a_large_deletion_releases_the_write_lock_between_parts(self):
        for number in range(450):
            self.store.append('decision', {'n': number}, 'campaign-a', f'sql-run-7-decision-{number}')
        self.store.append('run', {}, 'campaign-a', 'sql-run-7')
        original, deletes = self.store.connect, []
        from contextlib import contextmanager

        @contextmanager
        def connect():
            with original() as db:
                before = db.total_changes
                yield db
                deletes.append(db.total_changes - before)

        self.store.connect = connect
        self.assertEqual(self.store.purge_run('sql-run-7')['records'], 451)
        self.assertLessEqual(max(deletes), 200)

    def test_unknown_run_is_a_no_op(self):
        self.assertEqual(self.store.purge_run('sql-run-404')['runs'], 0)


if __name__ == '__main__':
    unittest.main()
