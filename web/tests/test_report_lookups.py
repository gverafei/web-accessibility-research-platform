"""The evaluation report must not read the whole evidence catalogue for every page."""
import tempfile
import unittest

from capture_report import remediation_source_verdict, verification_usage, visual_verdict
from harness.store import Store

PREFIX = 'sql-source-' + 'a' * 32
OTHER = 'sql-source-' + 'b' * 32


class ReportLookupTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.store = Store(temporary.name)
        for prefix, shot in ((PREFIX, '/a.png'), (OTHER, '/b.png')):
            self.store.append('capture', {'screenshot_path': shot}, ident=prefix + '-capture')
            self.store.append('evidence_verification', {'phase': 'baseline', 'status': 'verified' if shot == '/a.png' else 'rejected'},
                              ident=prefix + '-x-verification')
        with self.store.connect() as database:
            database.execute('CREATE TABLE calls (id TEXT PRIMARY KEY, logical_key TEXT UNIQUE, cost REAL,'
                             ' response_id TEXT, input_tokens INTEGER, output_tokens INTEGER)')
            database.executemany('INSERT INTO calls VALUES (?,?,?,?,?,?)', [
                ('1', PREFIX + '-x-verification:w1', .01, 'r1', 100, 20),
                ('2', PREFIX + '-x-verification:w2', .02, 'r2', 200, None),
                ('3', PREFIX + '-x-verification:w3', None, None, None, None),
                ('4', PREFIX + '-x-planning', 5, 'r4', 9000, 1),
                ('5', OTHER + '-x-verification:w1', 7, 'r5', 8000, 1)])

    def test_only_the_verification_of_this_page_is_read(self):
        self.assertEqual(verification_usage(self.store, '/a.png'), {'calls': 2, 'tokens': 320, 'cost_usd': .03})
        self.assertEqual(remediation_source_verdict(self.store, '/a.png')['status'], 'verified')
        self.assertIsNone(verification_usage(self.store, '/missing.png'))

    def test_every_lookup_uses_an_index_that_narrows_to_the_page(self):
        statements = []
        connect = self.store.connect

        from contextlib import contextmanager

        @contextmanager
        def traced():
            with connect() as database:
                database.set_trace_callback(statements.append)
                yield database
                database.set_trace_callback(None)
        self.store.connect = traced
        verification_usage(self.store, '/a.png')
        remediation_source_verdict(self.store, '/a.png')
        visual_verdict(self.store, 7)
        self.store.connect = connect
        looked_up = [sql for sql in statements if 'json_extract' in sql or 'logical_key' in sql]
        self.assertGreaterEqual(len(looked_up), 5)
        with connect() as database:
            for sql in looked_up:
                plan = ' '.join(row[3] for row in database.execute('EXPLAIN QUERY PLAN ' + sql))
                with self.subTest(sql=sql):
                    self.assertRegex(plan, r'_lookup|sqlite_autoindex')
                    self.assertNotIn('SCAN', plan)


if __name__ == '__main__':
    unittest.main()
