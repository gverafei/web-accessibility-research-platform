"""Two projects over every screen: nothing of one may appear in the other.

Needs a real MySQL; `scripts/run_tests.sh projects` starts a temporary one. The screens are read
from the route map, so a route added later is covered without changing this file.
"""
import os
import re
import unittest
from unittest.mock import MagicMock, patch

ENABLED = os.getenv('PROJECT_TEST_DB') == '1'
MARKS = {2: 'zzalpha', 3: 'zzbravo'}
MAIN = ('/', '/analytics', '/dashboard/activity', '/acquisition/new', '/evaluations', '/experiments/compose',
        '/experiments/import', '/remediation/launch', '/remediation/', '/comparisons', '/urls', '/urls/data',
        '/projects', '/taxonomy', '/models')


@unittest.skipUnless(ENABLED, 'needs the temporary MySQL of run_tests.sh projects')
class ProjectIsolationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from main import create_app
        patch('worker_health.status', return_value=None).start()
        cls.addClassCleanup(patch.stopall)
        cls.app = create_app()

    def setUp(self):
        with self.app.app_context():
            for table in ('browser_remediation_requests', 'comparison_members', 'comparison_studies', 'remediation_iterations', 'remediation_runs',
                          'experiment_results', 'experiments', 'projects', 'url_category_jobs'):
                self.sql('DELETE FROM ' + table)
            self.sql("INSERT INTO projects (id,name,created_at) VALUES (1,'General',NOW())")
            self.ids = {project: self.seed(project, mark) for project, mark in MARKS.items()}
        self.client = self.app.test_client()

    def sql(self, statement, values=()):
        from database import get_connection
        with self.app.app_context():
            connection = get_connection()
            cursor = connection.cursor(dictionary=True)
            try:
                cursor.execute(statement, values)
                rows = cursor.fetchall() if cursor.with_rows else cursor.lastrowid
                connection.commit()
                return rows
            finally:
                cursor.close()
                connection.close()

    def seed(self, project, mark):
        self.sql('INSERT INTO projects (id,name,created_at) VALUES (%s,%s,NOW())', (project, f'Study {project}'))
        experiment = self.sql("""INSERT INTO experiments (title,urls,status,created_at,completed_at,project_id)
            VALUES (%s,%s,'completed',NOW(),NOW(),%s)""", (f'Evaluation {mark}', f'https://{mark}.test/', project))
        result = self.page(experiment, f'https://{mark}.test/', f'Page {mark}')
        self.page(experiment, 'https://shared.test/', f'Shared {mark}')
        run = self.sql("""INSERT INTO remediation_runs (source_result_id,title,status,generator_provider,generator_model,
            reviewer_provider,reviewer_model,created_at,completed_at,total_cost_usd,baseline_axe)
            VALUES (%s,%s,'accepted','x','openai/gpt-6-luna','x','y',NOW(),NOW(),1,9)""", (result, f'Run {mark}'))
        iteration = self.sql("""INSERT INTO remediation_iterations (run_id,iteration_number,prompt_text,decision,
            generator_provider,generator_model,reviewer_provider,reviewer_model,created_at,axe_wcag_violations,
            lighthouse_score,output_url) VALUES (%s,1,'','accept','x','openai/gpt-6-luna','x','y',NOW(),1,99,%s)""",
            (run, f'http://dataset-server:8080/{mark}.html'))
        self.sql('UPDATE remediation_runs SET accepted_iteration_id=%s WHERE id=%s', (iteration, run))
        study = self.sql("""INSERT INTO comparison_studies (title,dimension_label,created_at,updated_at,project_id)
            VALUES (%s,'Group',NOW(),NOW(),%s)""", (f'Comparison {mark}', project))
        self.sql("""INSERT INTO comparison_members (comparison_id,source_result_id,source_experiment_id,locator,
            display_name,created_at) VALUES (%s,%s,%s,%s,%s,NOW())""",
            (study, result, experiment, f'https://{mark}.test/', f'Page {mark}'))
        return {'experiment_id': experiment, 'result_id': result, 'run_id': run, 'comparison_id': study,
                'iteration_id': iteration}

    def page(self, experiment, url, name):
        from result_portability import normalize_url
        return self.sql("""INSERT INTO experiment_results (experiment_id,url,normalized_url,display_name,status,
            axe_wcag_violations,lighthouse_score,created_at,evaluated_at)
            VALUES (%s,%s,%s,%s,'completed',9,80,NOW(),NOW())""", (experiment, url, normalize_url(url), name))

    def token(self):
        self.client.get('/p/2/projects')
        with self.client.session_transaction() as session:
            return session['csrf_token']

    def post(self, path, **values):
        return self.client.post(path, data=dict(values, csrf_token=self.token()))

    def project_of(self, table, identity):
        rows = self.sql(f'SELECT project_id FROM {table} WHERE id=%s', (identity,))
        return rows[0]['project_id'] if rows else None

    def test_every_screen_shows_only_its_project(self):
        own_seen = set()
        for project, mark in MARKS.items():
            other = next(value for key, value in MARKS.items() if key != project)
            for rule in self.app.url_map.iter_rules():
                if ('GET' not in rule.methods or rule.endpoint == 'static'
                        or not rule.arguments <= set(self.ids[project])):
                    continue
                path = rule.rule
                for name in rule.arguments:
                    path = re.sub(r'<(\w+:)?%s>' % name, str(self.ids[project][name]), path)
                query = '?q=zz' if 'search' in path else ''
                with self.subTest(project=project, path=path):
                    response = self.client.get(f'/p/{project}{path}{query}')
                    text = response.get_data().decode('utf-8', 'replace')
                    self.assertNotIn(other, text)
                    if mark in text:
                        own_seen.add(rule.endpoint)
                    if path in MAIN or rule.endpoint in ('experiments.experiment_report', 'remediation.run_detail',
                                                         'platform.comparison_detail'):
                        self.assertEqual(response.status_code, 200)
                        for link in re.findall(r'(?:href|action)="(/[^"]*)"', text):
                            self.assertTrue(link.startswith('/p/'), link)
        # The check would pass on empty screens: these must have shown their own records.
        self.assertLessEqual({'experiments.experiments', 'experiments.experiment_search_suggestions',
                              'experiments.experiment_report', 'remediation.runs', 'remediation.run_detail',
                              'platform.comparisons', 'platform.comparison_detail', 'platform.compose',
                              'platform.managed_urls_data', 'projects.index'} - {'projects.index'}, own_seen)

    def test_totals_count_one_project(self):
        self.sql('UPDATE remediation_runs SET total_cost_usd=50 WHERE id=%s', (self.ids[3]['run_id'],))
        totals = self.client.get('/p/2/dashboard/activity').get_json()['totals']
        self.assertEqual((totals['evaluations'], totals['runs'], totals['remediation_cost']), (1, 1, 1))
        self.assertEqual(self.client.get('/p/1/dashboard/activity').get_json()['totals']['runs'], 0)

    def test_a_record_opens_in_its_project_and_accepts_no_action_from_another(self):
        foreign = self.ids[3]
        for path in (f"/experiments/{foreign['experiment_id']}", f"/remediation/{foreign['run_id']}",
                     f"/comparisons/{foreign['comparison_id']}"):
            for prefix in ('', '/p/2'):
                with self.subTest(path=prefix + path):
                    response = self.client.get(prefix + path)
                    self.assertEqual((response.status_code, response.location), (302, '/p/3' + path))
        for path in (f"/experiments/{foreign['experiment_id']}/delete", f"/remediation/{foreign['run_id']}/delete",
                     f"/comparisons/{foreign['comparison_id']}/delete", f"/results/{foreign['result_id']}/display-name"):
            with self.subTest(path=path):
                self.assertEqual(self.post('/p/2' + path, display_name='x').status_code, 404)
        self.assertEqual(self.client.get(f"/p/2/remediation/{foreign['run_id']}/csv").status_code, 404)
        self.assertEqual(self.client.get('/p/99/evaluations').status_code, 404)

    def test_an_address_without_project_opens_the_last_one(self):
        self.assertEqual(self.client.get('/evaluations?q=a').location, '/p/1/evaluations?q=a')
        self.client.get('/p/3/evaluations')
        self.assertEqual(self.client.get('/evaluations').location, '/p/3/evaluations')

    def test_new_work_is_stored_in_the_open_project(self):
        response = self.post('/p/3/acquisition/new', urls='https://example.org/', title='Mine')
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.sql("SELECT project_id FROM experiments WHERE title='Mine'"), [{'project_id': 3}])
        self.post('/p/2/experiments/compose', result_ids=self.ids[2]['result_id'], title='Joined')
        self.assertEqual(self.sql("SELECT project_id FROM experiments WHERE title='Joined'"), [{'project_id': 2}])
        self.post('/p/2/comparisons/create', source_ref=f"result:{self.ids[2]['result_id']}", title='Pairs')
        self.assertEqual(self.sql("SELECT project_id FROM comparison_studies WHERE title='Pairs'"), [{'project_id': 2}])

    def test_results_of_another_project_cannot_be_combined_or_compared(self):
        self.post('/p/2/experiments/compose', result_ids=self.ids[3]['result_id'], title='Stolen')
        self.assertEqual(self.sql("SELECT id FROM experiments WHERE title='Stolen'"), [])
        self.post('/p/2/comparisons/create', title='Stolen', source_ref=f"result:{self.ids[3]['result_id']}")
        self.assertEqual(self.sql("""SELECT m.id FROM comparison_members m JOIN comparison_studies c
            ON c.id=m.comparison_id WHERE c.title='Stolen'"""), [])

    def test_renaming_a_page_leaves_the_same_address_of_another_project(self):
        own = self.sql("SELECT id FROM experiment_results WHERE display_name='Shared zzalpha'")[0]['id']
        self.assertEqual(self.post(f'/p/2/results/{own}/display-name', display_name='Renamed').status_code, 200)
        names = {row['display_name'] for row in
                 self.sql("SELECT display_name FROM experiment_results WHERE url='https://shared.test/'")}
        self.assertEqual(names, {'Renamed', 'Shared zzbravo'})

    def test_moving_an_evaluation_takes_its_runs(self):
        moved = self.ids[2]
        self.post('/p/2/projects/3/receive', experiment_ids=moved['experiment_id'])
        self.assertEqual(self.project_of('experiments', moved['experiment_id']), 3)
        self.assertNotIn('zzalpha', self.client.get('/p/2/remediation/').get_data(as_text=True))
        self.assertIn('zzalpha', self.client.get('/p/3/remediation/').get_data(as_text=True))
        # Only the open project gives evaluations away.
        self.post('/p/2/projects/2/receive', experiment_ids=self.ids[3]['experiment_id'])
        self.assertEqual(self.project_of('experiments', self.ids[3]['experiment_id']), 3)

    def remove(self, project, name, opened=2):
        with patch('routes.remediation.queue_harness_purge') as purge:
            response = self.post(f'/p/{opened}/projects/{project}/delete', confirmation=name)
        return response, purge

    def test_deleting_a_project_removes_what_it_holds_and_nothing_else(self):
        response, purge = self.remove(3, 'Study 3', opened=3)
        self.assertEqual(response.location, '/p/1/projects')
        self.assertEqual(purge.call_args.args[0], self.ids[3]['run_id'])
        self.assertEqual([row['id'] for row in self.sql('SELECT id FROM projects ORDER BY id')], [1, 2])
        for table in ('experiments', 'remediation_runs', 'comparison_studies'):
            self.assertEqual([row['title'][-7:] for row in self.sql(f'SELECT title FROM {table}')], ['zzalpha'], table)
        self.assertEqual(len(self.sql('SELECT id FROM experiment_results')), 2)

    def test_a_project_is_kept_without_its_name_with_active_work_or_when_it_is_the_last(self):
        self.remove(3, 'Study')
        self.sql("UPDATE remediation_runs SET status='running' WHERE id=%s", (self.ids[3]['run_id'],))
        self.remove(3, 'Study 3')
        self.assertEqual(len(self.sql('SELECT id FROM projects')), 3)
        self.assertEqual(len(self.sql('SELECT id FROM experiments')), 2)
        self.sql("UPDATE remediation_runs SET status='accepted' WHERE id=%s", (self.ids[3]['run_id'],))
        for identity, name in ((1, 'General'), (3, 'Study 3'), (2, 'Study 2')):
            self.remove(identity, name)
        self.assertEqual([row['id'] for row in self.sql('SELECT id FROM projects')], [2])

    def test_general_can_be_deleted_and_does_not_come_back(self):
        self.remove(1, 'General')
        self.assertEqual([row['id'] for row in self.sql('SELECT id FROM projects ORDER BY id')], [2, 3])
        self.assertEqual(self.app.test_client().get('/evaluations').location, '/p/2/evaluations')
        import projects
        from database import get_connection
        with self.app.app_context():
            connection = get_connection()
            cursor = connection.cursor()
            projects.ensure_schema(cursor, lambda *_args: None)
            connection.commit()
            cursor.close()
            connection.close()
        self.assertEqual(len(self.sql('SELECT id FROM projects')), 2)

    def submit(self, **body):
        """Post from the extension; only the evaluation is stored, nothing is launched."""
        import routes.extension_api as api
        from workspace_pipeline import insert_acquisition
        from database import get_connection

        def enqueue(_store, submission, settings, language):
            connection = get_connection()
            cursor = connection.cursor()
            identity = insert_acquisition(cursor, 'From the panel', submission['urls'],
                                          {'axe_standard': 'wcag22aa'}, False, language, '2026-12-20')
            connection.commit()
            cursor.close()
            connection.close()
            store.get.return_value = {'data': {'experiment_id': identity}}
            return f'ident-{identity}'

        store = MagicMock()
        with patch.object(api, '_available', return_value={'corpora': [{'id': 'c'}], 'verifiers': [{'id': 'v'}]}), \
                patch.object(api, 'submission_values', side_effect=lambda form, *_: {
                    'urls': [form['urls']], 'values': {'selected_model': form['selected_model']}}), \
                patch.object(api, 'enqueue', side_effect=enqueue), patch.object(api, '_store', return_value=store):
            return self.app.test_client().post('/api/browser-extension/requests', headers={'Accept-Language': 'en'},
                                               json={'url': 'https://panel.example/', 'selected_model': 'm', **body})

    def test_the_extension_stores_its_work_in_the_chosen_project(self):
        first = self.submit(project_id=3)
        self.assertEqual(first.status_code, 202, first.get_json())
        self.assertEqual(self.sql("SELECT project_id FROM experiments WHERE title='From the panel'"), [{'project_id': 3}])
        # The same page again is followed in its project and stored apart in another one.
        self.assertTrue(self.submit(project_id=3).get_json()['reused'])
        self.assertFalse(self.submit(project_id=2).get_json()['reused'])
        latest = self.app.test_client().get('/api/browser-extension/requests/latest?url=https://panel.example/&project_id=3')
        self.assertEqual(latest.get_json()['id'], first.get_json()['id'])
        self.assertFalse(self.submit().get_json()['reused'])  # Without a project: General.
        rows = self.sql("SELECT project_id FROM experiments WHERE title='From the panel' ORDER BY project_id")
        self.assertEqual([row['project_id'] for row in rows], [1, 2, 3])

    def test_the_extension_never_guesses_between_projects(self):
        self.remove(1, 'General')
        self.assertEqual(self.submit().status_code, 400)
        self.assertEqual(self.submit(project_id=1).status_code, 409)
        self.remove(3, 'Study 3')
        self.assertEqual(self.submit(project_id=3).status_code, 409)
        self.assertEqual(self.submit().status_code, 202)  # Only one project is left.
        self.assertEqual(self.sql("SELECT project_id FROM experiments WHERE title='From the panel'"), [{'project_id': 2}])

    def test_reuse_never_crosses_projects(self):
        """The verified cache and reused acquisitions only take work of the same project."""
        import json, tempfile
        from harness import verified_cache
        from jobs import reuse_frozen_evaluation
        (first, ids_a), (second, ids_b) = sorted(self.ids.items())
        candidate = tempfile.NamedTemporaryFile(suffix='.html', delete=False)
        outcome = json.dumps({'preserved_success': True, 'selected': {'original': False, 'technical': 'passed'},
                              'taxonomy_measurement': {'status': 'completed'}})
        self.sql("UPDATE remediation_runs SET cache_key='same', harness_outcome_json=%s WHERE id IN (%s,%s)",
                 (outcome, ids_a['run_id'], ids_b['run_id']))
        self.sql('UPDATE remediation_iterations SET output_path=%s', (candidate.name,))
        from database import get_connection
        with self.app.app_context():
            connection = get_connection(); cursor = connection.cursor(dictionary=True)
            try:
                found = verified_cache.find(cursor, 'same', ids_b['run_id'])
                self.assertIsNone(found)
                self.sql('UPDATE remediation_runs SET source_result_id=%s WHERE id=%s', (ids_b['result_id'], ids_a['run_id']))
                connection.commit()  # a new snapshot sees the change
                self.assertEqual(verified_cache.find(cursor, 'same', ids_b['run_id'])[0]['id'], ids_a['run_id'])
                self.sql("UPDATE experiments SET evaluation_signature='sig', source_type='url', axe_include_best_practices=0")
                newer = self.sql("""INSERT INTO experiments (title,urls,status,created_at,project_id,evaluation_signature,
                    source_type,axe_include_best_practices,reuse_cached_results) VALUES ('New','x','running',NOW(),%s,'sig','url',0,1)""", (second,))
                connection.commit()
                experiment = {'id': newer, 'reuse_cached_results': 1, 'evaluation_signature': 'sig', 'axe_include_best_practices': 0}
                copies = []
                with patch('jobs.frozen_evidence_complete', return_value=True), \
                        patch('jobs.clone_result', side_effect=lambda cursor, row, *a: copies.append(row['experiment_id']) or row):
                    reuse_frozen_evaluation(cursor, experiment, 'https://shared.test/')
                self.assertEqual(copies, [ids_b['experiment_id']])
            finally:
                cursor.close(); connection.close()

    def test_names_are_unique_and_required(self):
        for name in ('', 'Study 3', 'x' * 121):
            self.assertEqual(self.post('/p/2/projects', name=name).status_code, 302)
        self.assertEqual(len(self.sql('SELECT id FROM projects')), 3)


if __name__ == '__main__':
    unittest.main()
