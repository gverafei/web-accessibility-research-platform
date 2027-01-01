"""New acquisition (SoftwareX screen) queues a harness acquisition only."""
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from main import create_app


class NewAcquisitionTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.app = create_app({'TESTING': True, 'HARNESS_ROOT': self.temporary.name})
        self.client = self.app.test_client()
        self.settings = {'app_timezone': 'UTC', 'axe_standard': 'wcag22aa', 'axe_include_best_practices': 'false'}

    def token(self):
        self.client.get('/acquisition/new')
        with self.client.session_transaction() as session:
            return session['csrf_token']

    def test_form_renders_without_database_or_models(self):
        with patch('database.get_connection') as db:
            response = self.client.get('/acquisition/new')
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'name="urls"', response.data)
        self.assertIn(b'reuse_cached_results', response.data)
        db.assert_not_called()

    def test_post_requires_csrf(self):
        with patch('routes.platform.get_connection') as db:
            response = self.client.post('/acquisition/new', data={'urls': 'https://example.org/'})
        self.assertEqual(response.status_code, 400)
        db.assert_not_called()

    def test_invalid_urls_never_reach_the_database(self):
        token = self.token()
        for value in ('javascript:alert(1)', 'https://user:secret@example.org/', '  '):
            with self.subTest(value=value), patch('routes.platform.get_connection') as db:
                response = self.client.post('/acquisition/new', data={'csrf_token': token, 'urls': value})
                self.assertEqual(response.status_code, 200)
                db.assert_not_called()

    def test_valid_urls_queue_one_url_acquisition_without_remediation(self):
        token = self.token()
        connection = MagicMock()
        cursor = connection.cursor.return_value
        cursor.lastrowid = 42
        with patch('routes.platform.get_connection', return_value=connection), \
                patch('routes.platform.get_settings', return_value=self.settings), \
                patch('result_portability.evaluation_signature', return_value='signature'), \
                patch('workspace_pipeline.enqueue') as remediation:
            response = self.client.post('/acquisition/new', data={
                'csrf_token': token, 'title': 'Institutional pages',
                'urls': 'example.org\nhttps://example.org\nhttps://example.net/', 'reuse_cached_results': 'on'})
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers['Location'].endswith('/experiments/42'))
        sql, values = cursor.execute.call_args[0]
        self.assertIn('INSERT INTO experiments', sql)
        self.assertEqual(values[7], 'url')
        self.assertEqual(values[0], 'Institutional pages')
        self.assertEqual(values[1], 'https://example.org\nhttps://example.net/')
        self.assertEqual(values[3], '1920x1080')
        self.assertTrue(values[5])
        connection.commit.assert_called_once()
        remediation.assert_not_called()


    def test_tranco_source_pins_the_list_and_records_sample_and_reserves(self):
        token = self.token()
        connection = MagicMock()
        cursor = connection.cursor.return_value
        cursor.lastrowid = 7
        csv = '\n'.join(f'{rank},site-{rank}.example' for rank in range(1, 2001)).encode()
        form = {'csrf_token': token, 'source_type': 'tranco', 'tranco_seed': 'seed-1'}
        from tranco_sampling import TRANCO_STRATA
        for key, name, lower, upper in TRANCO_STRATA:
            form['tranco_label_' + key] = name
            form['tranco_count_' + key] = '3' if key == 'rank_1_1000' else '0'
        with patch('routes.platform.get_connection', return_value=connection), \
                patch('routes.platform.get_settings', return_value=self.settings), \
                patch('result_portability.evaluation_signature', return_value='signature'), \
                patch('tranco_sampling.fetch_latest_standard_list', return_value=(csv, 'top-1m.csv', 'LISTA1')) as fetch:
            response = self.client.post('/acquisition/new', data=form)
        self.assertEqual(response.status_code, 302)
        fetch.assert_called_once()
        experiment_sql, experiment_values = cursor.execute.call_args_list[0][0]
        self.assertIn("'evaluation',%s", experiment_sql)
        self.assertEqual(experiment_values[7], 'tranco')
        self.assertEqual(len(experiment_values[1].splitlines()), 3)
        sample_sql, sample_values = cursor.execute.call_args_list[1][0]
        self.assertIn('INSERT INTO tranco_samples', sample_sql)
        self.assertEqual((sample_values[1], sample_values[5]), ('LISTA1', 'seed-1'))
        import json
        roles = [item['role'] for item in json.loads(sample_values[9])]
        self.assertEqual(roles.count('selected'), 3)
        self.assertGreaterEqual(roles.count('reserve'), 10)

    def test_tranco_source_without_sites_is_refused_before_download(self):
        token = self.token()
        form = {'csrf_token': token, 'source_type': 'tranco', 'tranco_seed': 'seed-1'}
        with patch('tranco_sampling.fetch_latest_standard_list') as fetch, \
                patch('routes.platform.get_connection') as db:
            response = self.client.post('/acquisition/new', data=form)
        self.assertEqual(response.status_code, 200)
        fetch.assert_not_called()
        db.assert_not_called()


if __name__ == '__main__':
    unittest.main()


class AcquisitionLimitAndChainTests(NewAcquisitionTests):
    """Typed URLs are capped; automatic remediation goes through the workspace chain."""

    def test_more_urls_than_the_limit_never_reach_the_database(self):
        from workspace_pipeline import MAX_ACQUISITION_URLS
        token = self.token()
        urls = '\n'.join(f'https://example.org/{i}' for i in range(MAX_ACQUISITION_URLS + 1))
        with patch('routes.platform.get_connection') as db, \
                patch('routes.platform.get_settings', return_value=self.settings):
            response = self.client.post('/acquisition/new', data={'csrf_token': token, 'urls': urls})
        self.assertEqual(response.status_code, 200)
        db.assert_not_called()

    def test_automatic_remediation_queues_the_workspace_chain(self):
        token = self.token()
        with patch('routes.platform.get_connection') as db, \
                patch('routes.platform.get_settings', return_value=self.settings), \
                patch('routes.platform._queue_with_remediation', return_value=77) as chain:
            response = self.client.post('/acquisition/new', data={
                'csrf_token': token, 'urls': 'https://example.org/\nhttps://example.net/',
                'auto_remediate': 'on', 'strategy': 'P3', 'selected_model': 'choice-x'})
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers['Location'].endswith('/experiments/77'))
        form, _settings, urls, _title, source = chain.call_args[0]
        self.assertEqual(urls, ['https://example.org/', 'https://example.net/'])
        self.assertEqual(source, 'url')
        self.assertEqual(form['strategy'], 'P3')
        # With automatic remediation the plain acquisition INSERT is not used.
        sqls = [call[0][0] for call in db.return_value.cursor.return_value.execute.call_args_list]
        self.assertFalse(any('INSERT INTO experiments' in sql for sql in sqls))
