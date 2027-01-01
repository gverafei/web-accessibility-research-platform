"""Manage URLs (SoftwareX screen) on the harness: CSRF, names and WebAIM categories."""
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from main import create_app


class ManageUrlsTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.app = create_app({'TESTING': True, 'HARNESS_ROOT': self.temporary.name})
        self.client = self.app.test_client()

    def headers(self):
        self.client.get('/acquisition/new')
        with self.client.session_transaction() as session:
            return {'X-CSRF-Token': session['csrf_token']}

    def fake_db(self, row):
        connection = MagicMock()
        connection.cursor.return_value.fetchone.return_value = row
        return connection

    def test_every_post_needs_the_csrf_header(self):
        for path in ('/results/2/display-name', '/urls/2/site-category',
                     '/urls/auto-categorize', '/urls/auto-categorize/stop'):
            with self.subTest(path=path), patch('routes.platform.get_connection') as db:
                self.assertEqual(self.client.post(path, json={}).status_code, 400)
                db.assert_not_called()

    def test_rename_rejects_empty_or_long_names_before_the_database(self):
        headers = self.headers()
        for name in ('', '   ', 'x' * 161):
            with self.subTest(length=len(name)), patch('routes.platform.get_connection') as db:
                response = self.client.post('/results/2/display-name', json={'display_name': name}, headers=headers)
                self.assertEqual(response.status_code, 400)
                db.assert_not_called()

    def test_rename_updates_every_result_and_member_of_the_same_url(self):
        connection = self.fake_db({'id': 2, 'normalized_url': 'https://example.com/'})
        with patch('routes.platform.get_connection', return_value=connection):
            response = self.client.post('/results/2/display-name', json={'display_name': ' Ejemplo '},
                                        headers=self.headers())
        self.assertEqual(response.get_json(), {'ok': True, 'display_name': 'Ejemplo'})
        statements = [call.args for call in connection.cursor.return_value.execute.call_args_list]
        self.assertIn(('Ejemplo', 'https://example.com/', 1), [values for _sql, values in statements[1:]])
        self.assertTrue(any('comparison_members' in sql for sql, _values in statements))
        connection.commit.assert_called_once()

    def test_category_outside_the_webaim_vocabulary_is_refused(self):
        with patch('routes.platform.get_connection') as db:
            response = self.client.post('/urls/2/site-category', json={'site_category': 'Invented'},
                                        headers=self.headers())
        self.assertEqual(response.status_code, 400)
        db.assert_not_called()

    def test_missing_observation_is_404(self):
        with patch('routes.platform.get_connection', return_value=self.fake_db(None)):
            response = self.client.post('/urls/9/site-category', json={'site_category': 'Technology'},
                                        headers=self.headers())
        self.assertEqual(response.status_code, 404)

    def test_auto_categorize_with_unknown_model_never_queues(self):
        with patch('routes.platform.get_connection') as db, \
                patch('routes.platform.resolve_category_model', side_effect=ValueError('unknown')):
            response = self.client.post('/urls/auto-categorize', json={'model': 'nope'}, headers=self.headers())
        self.assertEqual(response.status_code, 400)
        db.assert_not_called()


    def test_comparison_posts_need_csrf(self):
        for path in ('/comparisons/create', '/comparisons/1/members', '/comparisons/1/update',
                     '/comparisons/1/settings', '/comparisons/1/members/delete', '/comparisons/1/baseline',
                     '/comparisons/1/order', '/comparisons/1/delete'):
            with self.subTest(path=path), patch('routes.platform_comparisons.get_connection') as db:
                self.assertEqual(self.client.post(path, data={}).status_code, 400)
                db.assert_not_called()

    def test_every_page_attaches_the_token_to_same_origin_posts(self):
        with patch('database.get_connection'):
            page = self.client.get('/acquisition/new').get_data(as_text=True)
        self.assertIn("headers.set('X-CSRF-Token',token())", page)
        self.assertIn("field.name='csrf_token'", page)
        self.assertIn('url.origin===location.origin', page)


if __name__ == '__main__':
    unittest.main()
