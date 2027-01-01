"""Frozen evidence travels inside .warp v4 and is restored beside the imported capture."""
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import MagicMock, patch

from result_portability import (decode_evidence, snapshot_evidence_files, validate_archive_artifacts,
                                validate_portable_payload)
from warp_export import portable_manifest


class PortableEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name) / 'raw'
        experiment = self.root / 'experiment_1'
        experiment.mkdir(parents=True)
        self.shot = experiment / 'page.jpg'
        self.shot.write_bytes(b'jpeg-0')
        (experiment / 'page.jpg.resources.json').write_text(json.dumps({'assets': [{'body': 'PGh0bWw+'}]}))
        second = experiment / 'page-1.jpg'
        second.write_bytes(b'jpeg-1')
        (experiment / 'page.jpg.segments.json').write_text(json.dumps({'segments': [
            {'path': str(self.shot), 'y': 0}, {'path': str(second), 'y': 1080}]}))
        self.row = {'id': 1, 'url': 'https://example.com/', 'screenshot_path': str(self.shot)}

    def package(self):
        payload, files = portable_manifest({'format': 'warp-experiment', 'experiment': {}, 'environment': []},
                                           [self.row], artifact_root=str(self.root))
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, 'w') as archive:
            archive.writestr('experiment.json', json.dumps(payload))
            for path, name in files:
                archive.write(path, name)
        return payload, zipfile.ZipFile(buffer)

    def test_companions_are_listed_in_segment_order(self):
        keys = [key for key, _path in snapshot_evidence_files(str(self.shot), str(self.root))]
        self.assertEqual(keys, ['resources', 'segments', 'segment-0', 'segment-1'])

    def test_segment_outside_the_results_root_is_not_portable(self):
        (self.shot.parent / 'page.jpg.segments.json').write_text(json.dumps({'segments': [{'path': '/etc/hosts'}]}))
        keys = [key for key, _path in snapshot_evidence_files(str(self.shot), str(self.root))]
        self.assertEqual(keys, ['resources'])

    def test_round_trip_restores_evidence_with_rewritten_segment_paths(self):
        payload, archive = self.package()
        validate_portable_payload(payload)
        validate_archive_artifacts(payload, archive)
        target = Path(self.temporary.name) / 'imported' / 'import_page.jpg'
        target.parent.mkdir()
        target.write_bytes(b'jpeg-0')
        restored = decode_evidence({'screenshot_path': str(target)}, payload['results'][0], archive)
        self.assertEqual(restored['screenshot_path'], str(target))
        self.assertEqual(json.loads(Path(str(target) + '.resources.json').read_text())['assets'][0]['body'], 'PGh0bWw+')
        segments = json.loads(Path(str(target) + '.segments.json').read_text())['segments']
        self.assertEqual([Path(item['path']).read_bytes() for item in segments], [b'jpeg-0', b'jpeg-1'])
        self.assertTrue(all(str(target.parent) in item['path'] for item in segments))
        self.assertEqual([item['y'] for item in segments], [0, 1080])

    def test_tampered_evidence_is_refused(self):
        payload, archive = self.package()
        payload['results'][0]['evidence']['resources']['sha256'] = '0' * 64
        target = Path(self.temporary.name) / 'import_page.jpg'
        with self.assertRaises(ValueError):
            decode_evidence({'screenshot_path': str(target)}, payload['results'][0], archive)

    def test_invalid_evidence_entries_fail_validation_before_import(self):
        payload, archive = self.package()
        for change in (lambda e: e.update({'../escape': e['resources']}),
                       lambda e: e.pop('segments'),
                       lambda e: e['resources'].update({'member': 'artifacts/../x'})):
            with self.subTest(change=change):
                broken = json.loads(json.dumps(payload))
                change(broken['results'][0]['evidence'])
                with self.assertRaises(ValueError):
                    validate_portable_payload(broken)

    def test_unreferenced_evidence_member_is_refused(self):
        payload, archive = self.package()
        payload['results'][0]['evidence'].pop('resources')
        with self.assertRaises(ValueError):
            validate_archive_artifacts(payload, archive)


class EvaluationRoutesTests(unittest.TestCase):
    def setUp(self):
        from main import create_app
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.client = create_app({'TESTING': True, 'HARNESS_ROOT': self.temporary.name}).test_client()

    def test_compose_remove_and_import_need_csrf(self):
        for path in ('/experiments/compose', '/experiments/3/urls/remove', '/experiments/import'):
            with self.subTest(path=path), patch('routes.platform_evaluations.get_connection') as db:
                self.assertEqual(self.client.post(path, data={'result_ids': '1'}).status_code, 400)
                db.assert_not_called()

    def test_removal_never_orphans_a_remediation_run(self):
        self.client.get('/acquisition/new')
        with self.client.session_transaction() as session:
            token = session['csrf_token']
        connection = MagicMock()
        cursor = connection.cursor.return_value
        cursor.fetchone.side_effect = [{'id': 3, 'status': 'completed'}]
        cursor.fetchall.side_effect = [[{'id': 7, 'screenshot_path': None}], [{'id': 12}]]
        with patch('routes.platform_evaluations.get_connection', return_value=connection):
            response = self.client.post('/experiments/3/urls/remove', data={'csrf_token': token, 'result_ids': '7'})
        self.assertEqual(response.status_code, 302)
        self.assertFalse(any('DELETE' in call.args[0] for call in cursor.execute.call_args_list))
        connection.commit.assert_not_called()


if __name__ == '__main__':
    unittest.main()
