import json
import tempfile
import unittest
from pathlib import Path

from harness.store import Store
from harness.audit_files import readable_raw_result


class AuditFilesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.store = Store(str(root / 'store'))
        self.restored = root / 'restored'
        self.raw = root / 'origin_x'
        self.raw.mkdir()
        self.axe = json.dumps({'violations': [{'id': 'image-alt', 'tags': ['wcag2a'], 'nodes': []}]}).encode()
        (self.raw / 'axe.json').write_bytes(self.axe)
        (self.raw / 'lighthouse.json').write_bytes(b'{"categories": {}}')
        artifacts = {'axe': self.store.blob(self.axe, 'axe_audit', 'c', 'application/json')['id'],
                     'lighthouse': self.store.blob(b'{"categories": {}}', 'lighthouse_audit', 'c', 'application/json')['id']}
        self.audit = {'data': {'artifacts': artifacts, 'raw_result': {
            'axe': {'raw_path': str(self.raw / 'axe.json'), 'axe_wcag_violations': 1},
            'lighthouse': {'raw_path': str(self.raw / 'lighthouse.json'), 'accessibility_score': 90}}}}

    def tearDown(self):
        self.tmp.cleanup()

    def test_present_files_are_returned_unchanged(self):
        result = readable_raw_result(self.store, self.audit, self.restored)
        self.assertIs(result, self.audit['data']['raw_result'])
        self.assertFalse(self.restored.exists())

    def test_missing_file_is_restored_from_its_blob(self):
        (self.raw / 'axe.json').unlink()
        result = readable_raw_result(self.store, self.audit, self.restored)
        restored = Path(result['axe']['raw_path'])
        self.assertTrue(restored.is_file())
        self.assertEqual(restored.read_bytes(), self.axe)
        self.assertEqual(restored.name, 'axe.json')
        self.assertEqual(result['axe']['axe_wcag_violations'], 1)
        self.assertEqual(result['lighthouse']['raw_path'], str(self.raw / 'lighthouse.json'))
        # The stored record is not modified.
        self.assertEqual(self.audit['data']['raw_result']['axe']['raw_path'], str(self.raw / 'axe.json'))
        # The repair prompt's evidence reader sees the findings again.
        from remediation_jobs import axe_failure_evidence
        self.assertEqual(axe_failure_evidence(result['axe']['raw_path'])[0]['rule'], 'image-alt')

    def test_audit_without_artifacts_is_left_as_is(self):
        (self.raw / 'axe.json').unlink()
        self.audit['data']['artifacts'] = {}
        result = readable_raw_result(self.store, self.audit, self.restored)
        self.assertEqual(result['axe']['raw_path'], str(self.raw / 'axe.json'))


if __name__ == '__main__':
    unittest.main()
