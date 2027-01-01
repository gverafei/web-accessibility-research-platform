import os
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import routes.remediation as remediation

CITED = 'origin_11111111-1111-1111-1111-111111111111'
IN_MYSQL = 'origin_22222222-2222-2222-2222-222222222222'
ORPHAN = 'origin_33333333-3333-3333-3333-333333333333'
RECENT = 'origin_44444444-4444-4444-4444-444444444444'


class AuditOutputCollectionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.results = root / 'raw'
        for name in (CITED, IN_MYSQL, ORPHAN, RECENT, 'experiment_7'):
            (self.results / name).mkdir(parents=True)
            (self.results / name / 'axe.json').write_text('{}')
            if name != RECENT:
                old = time.time() - 7200
                os.utime(self.results / name, (old, old))
        harness = root / 'harness'; harness.mkdir()
        with sqlite3.connect(harness / 'catalogue.sqlite3') as db:
            db.execute('CREATE TABLE records (payload TEXT)')
            db.execute('INSERT INTO records VALUES (?)', (f'{{"path": "/results/raw/{CITED}/axe.json"}}',))
        self.env = patch.dict(os.environ, {'HARNESS_ROOT': str(harness)})
        self.env.start()
        cursor = MagicMock()
        cursor.fetchall.side_effect = [[('remediation_iterations', 'axe_raw_path')],
                                       [(f'/results/raw/{IN_MYSQL}/axe.json',)]]
        connection = MagicMock(); connection.cursor.return_value = cursor
        self.db = patch.object(remediation, 'get_connection', return_value=connection)
        self.db.start()

    def tearDown(self):
        self.db.stop(); self.env.stop(); self.tmp.cleanup()

    def test_removes_only_old_folders_nobody_cites(self):
        summary = remediation.remove_unreferenced_audit_outputs(str(self.results))
        self.assertEqual(summary['removed'], 1)
        self.assertEqual(sorted(path.name for path in self.results.iterdir()),
                         sorted([CITED, IN_MYSQL, RECENT, 'experiment_7']))

    def test_dry_run_removes_nothing(self):
        summary = remediation.remove_unreferenced_audit_outputs(str(self.results), dry_run=True)
        self.assertEqual(summary['removed'], 1)
        self.assertTrue((self.results / ORPHAN).is_dir())


if __name__ == '__main__':
    unittest.main()
