"""Browser extension API on the harness: origin guard, P0–P5, reuse and safe delivery."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from main import create_app
import routes.extension_api as api

EXTENSION = {'Origin': 'chrome-extension://abcdef'}
AVAILABLE = {'corpora': [{'id': 'corpus-1'}], 'verifiers': [{'id': 'verifier-a'}, {'id': 'verifier-b', 'is_default': True}]}
SETTINGS = {'app_timezone': 'UTC'}
PROJECTS = [{'id': 4, 'name': 'Study'}, {'id': 1, 'name': 'General'}]


class ExtensionApiTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.client = create_app({'TESTING': True, 'HARNESS_ROOT': self.temporary.name}).test_client()

    def connection(self, reusable=()):
        conn = MagicMock()
        cursor = conn.cursor.return_value
        cursor.fetchone.return_value = {'locked': 1}
        cursor.fetchall.return_value = list(reusable)
        cursor.lastrowid = 31
        return conn

    def post(self, body, conn, available=AVAILABLE, projects=PROJECTS, language='en'):
        store = MagicMock()
        store.get.return_value = {'data': {'experiment_id': 12}}
        with patch.object(api, 'get_settings', return_value=SETTINGS), \
                patch.object(api, '_available', return_value=available), \
                patch.object(api, 'common_conditions', return_value={'axe': 5, 'lighthouse': 90}), \
                patch.object(api, 'model_choices', return_value=[{'id': 'm', 'tier': 'low'}]), \
                patch.object(api, 'submission_values', side_effect=lambda form, *_: {'values': {'selected_model': form['selected_model']}, 'form': form}) as values, \
                patch.object(api, 'enqueue', return_value='ident-1') as enqueue, \
                patch.object(api, '_store', return_value=store), \
                patch.object(api.projects, 'choices', return_value=projects), \
                patch.object(api, 'get_connection', return_value=conn):
            response = self.client.post('/api/browser-extension/requests', json=body,
                                        headers={**EXTENSION, 'Accept-Language': language})
        return response, values, enqueue

    def test_web_pages_cannot_call_and_get_no_cors_grant(self):
        with patch.object(api, 'get_connection') as db:
            response = self.client.post('/api/browser-extension/requests', json={'url': 'https://example.org/'},
                                        headers={'Origin': 'https://evil.example'})
            self.assertEqual(response.status_code, 403)
            self.assertNotIn('Access-Control-Allow-Origin', response.headers)
            self.assertEqual(self.client.post('/api/browser-extension/requests', data={'url': 'https://example.org/'},
                                              headers=EXTENSION).status_code, 415)
            db.assert_not_called()
        preflight = self.client.options('/api/browser-extension/requests', headers=EXTENSION)
        self.assertEqual(preflight.headers['Access-Control-Allow-Origin'], 'chrome-extension://abcdef')

    def test_configuration_offers_models_and_the_six_policies_in_both_languages(self):
        with patch.object(api, 'get_settings', return_value=SETTINGS), \
                patch.object(api, 'model_choices', return_value=[{'id': 'm', 'name': 'M', 'tier': 'low', 'is_default': True}]), \
                patch.object(api.projects, 'choices', return_value=PROJECTS), \
                patch.object(api, 'decision_choices', return_value=[{'name': 'Other'}, {'name': 'Decider', 'is_default': True}]), \
                patch.object(api, '_available', return_value={'corpora': [], 'verifiers': AVAILABLE['verifiers']}):
            data = self.client.get('/api/browser-extension/configuration', headers=EXTENSION).get_json()
        self.assertEqual(data['engine'], 'harness')
        self.assertEqual([policy['key'] for policy in data['policies']], ['P0', 'P1', 'P2', 'P3', 'P4', 'P5'])
        self.assertEqual(data['default_policy'], 'P2')
        self.assertEqual(data['ui_copy']['es']['policies'][2]['name'], 'Reparación coordinada')
        self.assertEqual((data['projects'], data['default_project']), (PROJECTS, 1))
        self.assertEqual(data['decision_model'], 'Decider')
        self.assertIn('decision model', data['ui_copy']['en']['adaptive'])
        self.assertEqual(data['limits'], {'cost_usd': 2, 'iterations': 10, 'seconds': 900})
        self.assertFalse(data['ready'])
        self.assertEqual(data['missing'], ['ACT corpus'])

    def test_submission_uses_the_new_remediation_path_with_stored_captures_allowed(self):
        conn = self.connection()
        response, values, enqueue = self.post({'url': 'https://example.org/', 'selected_model': 'm', 'strategy': 'P4'}, conn)
        self.assertEqual(response.status_code, 202)
        form = values.call_args.args[0]
        self.assertEqual((form['strategy'], form['harness_verifier'], form['harness_corpus']), ('P4', 'verifier-b', 'corpus-1'))
        self.assertEqual((form['reuse_cached_results'], form['act_grounding'], form['max_cost_usd']), ('on', 'on', '2'))
        enqueue.assert_called_once()
        insert = [call for call in conn.cursor.return_value.execute.call_args_list if 'INSERT INTO browser' in call.args[0]][0]
        saved = json.loads(insert.args[1][-1])
        self.assertEqual(saved, {'engine': 'harness', 'selected_model': 'm', 'strategy': 'P4',
                                 'act_grounding': True, 'submission_id': 'ident-1'})

    def test_force_rerun_captures_live_and_skips_reuse(self):
        conn = self.connection(reusable=[{'id': 3, 'configuration_json': json.dumps(
            {'engine': 'harness', 'selected_model': 'm', 'strategy': 'P2', 'act_grounding': True}),
            'remediation_run_id': 4, 'run_status': 'running'}])
        response, values, _ = self.post({'url': 'https://example.org/', 'selected_model': 'm', 'force_rerun': True}, conn)
        self.assertEqual(response.status_code, 202)
        self.assertNotIn('reuse_cached_results', values.call_args.args[0])
        self.assertNotIn('verified_cache', values.call_args.args[0])  # A stored remediation is not a repetition.

    def test_a_project_is_needed_and_its_refusal_is_read_in_the_language_of_the_panel(self):
        others = [{'id': 4, 'name': 'Study'}, {'id': 5, 'name': 'Other'}]
        for body, status, text in (({}, 400, 'Elige el proyecto'), ({'project_id': 9}, 409, 'se borró'),
                                   ({'project_id': '4'}, 409, 'se borró')):
            with self.subTest(body=body):
                response, _, enqueue = self.post({'url': 'https://example.org/', **body}, self.connection(),
                                                 projects=others, language='es')
                self.assertEqual(response.status_code, status)
                self.assertIn(text, response.get_json()['error'])
                enqueue.assert_not_called()

    def test_progress_is_read_in_the_language_of_the_panel_and_stored_as_recorded(self):
        conn = self.connection()
        stored = []
        conn.cursor.return_value.execute.side_effect = lambda sql, values=(): stored.append((sql, values))
        result = {'status': 'failed', 'message': 'The acquisition record was removed.'}
        with patch.object(api, 'request_payload', return_value=result), self.client.application.test_request_context(
                headers={'Accept-Language': 'es'}):
            data = api._respond(conn.cursor(), conn, {'id': 8, 'url': 'https://example.org/'}).get_json()
        self.assertEqual(data['message'], 'Se eliminó el registro de la adquisición.')
        self.assertEqual(stored[0][1][1], 'The acquisition record was removed.')

    def test_identical_running_request_is_returned_instead_of_spending_again(self):
        conn = self.connection(reusable=[{'id': 3, 'configuration_json': json.dumps(
            {'engine': 'harness', 'selected_model': 'm', 'strategy': 'P2', 'act_grounding': True}),
            'remediation_run_id': 4, 'run_status': 'running'}])
        response, _, enqueue = self.post({'url': 'https://example.org/', 'selected_model': 'm'}, conn)
        self.assertEqual(response.get_json(), {'id': 3, 'status': 'running', 'reused': True})
        enqueue.assert_not_called()

    def test_a_remediation_launched_from_the_platform_is_followed_instead_of_spending_again(self):
        conn = self.connection()
        cursor = conn.cursor.return_value
        stored = {'run_id': 285, 'run_status': 'accepted', 'experiment_id': 140, 'output_path': '/datasets/remediations/285/c.html'}
        cursor.fetchall.side_effect = [[], [stored]]
        with patch.object(api, '_candidate', return_value=Path('/datasets/remediations/285/c.html')):
            response, _, enqueue = self.post({'url': 'https://example.org/', 'selected_model': 'm', 'strategy': 'P5',
                                              'project_id': 4}, conn)
        self.assertEqual(response.get_json(), {'id': 31, 'status': 'accepted', 'reused': True})
        enqueue.assert_not_called()
        query, values = [call.args for call in cursor.execute.call_args_list if 'FROM remediation_runs rr' in call.args[0]][0]
        self.assertIn('e.project_id=%s', query)
        self.assertEqual(values[0:2], ('https://example.org/', 4))
        self.assertEqual(values[-4:], ('P5', True, 'P5', 'm'))
        insert = [call.args[1] for call in cursor.execute.call_args_list if 'INSERT INTO browser' in call.args[0]][0]
        self.assertEqual(insert[2:4], (140, 285))
        self.assertEqual(json.loads(insert[-1])['reused_run_id'], 285)

    def test_a_platform_remediation_without_its_candidate_is_not_followed(self):
        conn = self.connection()
        conn.cursor.return_value.fetchall.side_effect = [[], [{'run_id': 285, 'run_status': 'accepted',
                                                              'experiment_id': 140, 'output_path': '/gone.html'}]]
        response, _, enqueue = self.post({'url': 'https://example.org/', 'selected_model': 'm', 'project_id': 4}, conn)
        self.assertEqual(response.status_code, 202)
        enqueue.assert_called_once()

    def test_invalid_input_or_unready_platform_never_queues(self):
        for body, available, status in (({'url': 'ftp://x'}, AVAILABLE, 400),
                                        ({'url': 'https://example.org/', 'strategy': 'P9'}, AVAILABLE, 400),
                                        ({'url': 'https://example.org/', 'use_rag': 'yes'}, AVAILABLE, 400),
                                        ({'url': 'https://example.org/'}, {'corpora': [], 'verifiers': []}, 409)):
            with self.subTest(body=body):
                response, _, enqueue = self.post(body, self.connection(), available)
                self.assertEqual(response.status_code, status)
                enqueue.assert_not_called()

    def payload(self, run):
        cursor = MagicMock()
        cursor.fetchone.side_effect = [run, {'axe_wcag_violations': 0, 'axe_violations': 2, 'lighthouse_score': 100}]
        item = {'id': 8, 'url': 'https://example.org/', 'remediation_run_id': 4,
                'configuration_json': json.dumps({'engine': 'harness', 'selected_model': 'm', 'strategy': 'P2'})}
        with self.client.application.test_request_context():
            return api.request_payload(cursor, item)

    def test_only_the_retained_candidate_is_delivered(self):
        base = {'id': 4, 'progress_percent': 100, 'max_axe': 5, 'min_lighthouse': 90,
                'baseline_axe': 12, 'baseline_lighthouse': 70}
        accepted = self.payload(dict(base, status='accepted', accepted_iteration_id=40))
        self.assertTrue(accepted['candidate_url'].endswith('/api/browser-extension/requests/8/candidate'))
        self.assertEqual(accepted['measurements']['targets']['axe'], 5)
        free = self.payload(dict(base, status='accepted', accepted_iteration_id=40, targets_enabled=0))
        self.assertEqual(free['measurements']['targets'], {})  # Its stored 0/100 are not goals.
        self.assertEqual(accepted['measurements']['final'], {'axe': 0, 'lighthouse': 100, 'ibm': None, 'ibm_score': None})
        retained = self.payload(dict(base, status='completed_with_warnings', accepted_iteration_id=None))
        self.assertNotIn('candidate_url', retained)
        self.assertEqual(retained['measurements']['final'], {})
        self.assertEqual(retained['measurements']['original'], {'axe': 12, 'lighthouse': 70, 'ibm': None, 'ibm_score': None})

    def test_old_platform_requests_are_not_resumed(self):
        with self.client.application.test_request_context():
            result = api.request_payload(MagicMock(), {'id': 1, 'url': 'https://example.org/',
                                                       'configuration_json': json.dumps({'preservation_level': 2})})
        self.assertEqual(result['status'], 'failed')

    def test_candidate_outside_the_remediation_folder_is_never_served(self):
        self.assertIsNone(api._candidate('/etc/hosts'))
        self.assertIsNone(api._candidate(None))
        root = Path(self.temporary.name) / 'remediations'
        root.mkdir()
        page = root / 'run' / 'candidate.html'
        page.parent.mkdir()
        page.write_text('<html></html>')
        with patch.object(api, 'DATASET_ROOT', self.temporary.name):
            self.assertEqual(api._candidate(str(page)), page.resolve())


if __name__ == '__main__':
    unittest.main()
