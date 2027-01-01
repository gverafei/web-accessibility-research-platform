import sys
import sqlite3
import unittest
from pathlib import Path
from unittest.mock import Mock, patch


APP_DIR = Path(__file__).resolve().parents[1] / "app"
sys.path.insert(0, str(APP_DIR))

from jobs import pending_evaluation_urls, record_evaluator_interruption, request_evaluation, reuse_frozen_evaluation, process_experiment


class EvaluationRequestTests(unittest.TestCase):
    def full_top_stratum(self, retries):
        from tranco_sampling import sample_tranco
        ranking = [(rank, f"site-{rank}.example") for rank in range(1, 501)]
        candidates, strata = sample_tranco(ranking, "TEST123", "census", {"rank_1_1000": 500}, 500)
        for item in candidates:
            item["retry_count"] = retries
        failures = [{"id": i + 1, "url": item["url"], "error_message": "DNS failure"}
                    for i, item in enumerate(candidates[300:])]
        cursor = Mock()
        cursor.fetchone.return_value = {"candidates": candidates, "strata": strata,
                                       "list_id": "TEST123", "sampling_seed": "census"}
        cursor.fetchall.return_value = failures
        experiment = {"id": 71, "source_type": "tranco",
                      "urls": "\n".join(item["url"] for item in candidates)}
        return cursor, experiment



    def test_resume_skips_completed_and_failed_results_but_not_interrupted_url(self):
        urls = ["https://complete.test/", "https://failed.test/", "https://pending.test/"]
        existing = {
            urls[0]: {"status": "completed", "source_snapshot_path": "/results/source.html"},
            urls[1]: {"status": "failed", "source_snapshot_path": None},
        }
        self.assertEqual(pending_evaluation_urls(urls, existing), [urls[2]])

    def test_a_restart_acquires_again_the_page_whose_verification_was_cut(self):
        from jobs import discard_interrupted
        rows = {'cut': {'id': 1, 'status': 'completed', 'provenance': 'fresh', 'acquisition_verification': None, 'source_snapshot_path': '/x.html'},
                'done': {'id': 2, 'status': 'completed', 'provenance': 'fresh', 'acquisition_verification': 'admitted'},
                'reused': {'id': 3, 'status': 'completed', 'provenance': 'cache', 'acquisition_verification': None},
                'failed': {'id': 4, 'status': 'failed', 'provenance': 'fresh', 'acquisition_verification': None}}
        cursor = Mock()
        with patch('accessibility_taxonomy.inventory.discard_acquired') as discard:
            discard_interrupted(cursor, {'verify_acquisitions': 0}, rows)
            self.assertEqual(len(rows), 4)
            discard_interrupted(cursor, {'verify_acquisitions': 1}, rows)
        self.assertEqual(sorted(rows), ['done', 'failed', 'reused'])
        self.assertEqual([call.args[1] for call in cursor.execute.call_args_list], [(1,)])
        discard.assert_called_once_with('/x.html')

    def test_evaluator_outage_requeues_without_creating_failed_result(self):
        cursor = Mock()
        record_evaluator_interruption(cursor, 131, 77, ConnectionError("evaluator down"), 10.0, "end")
        self.assertEqual(cursor.execute.call_count, 2)
        attempt_sql, attempt_values = cursor.execute.call_args_list[0].args
        self.assertIn("status='interrupted'", attempt_sql)
        self.assertEqual(attempt_values, ("end", 10.0, "evaluator down", 77))
        experiment_sql, experiment_values = cursor.execute.call_args_list[1].args
        self.assertIn("status='queued'", experiment_sql)
        self.assertEqual(experiment_values, (131,))



    def test_retries_a_transient_evaluator_disconnect(self):
        app = Mock(config={"EVALUATOR_URL": "http://evaluator:3000"})
        successful = Mock()
        successful.raise_for_status.return_value = None
        successful.json.return_value = {"results": []}
        import requests
        with patch("jobs.requests.post", side_effect=[
            requests.ConnectionError("closed"), successful,
        ]) as post, patch("jobs.time.sleep") as sleep:
            self.assertEqual(request_evaluation(app, {"urls": ["https://example.com"]}), {"results": []})
        self.assertEqual(post.call_count, 2)
        sleep.assert_called_once_with(5)

    def test_raises_after_three_disconnects(self):
        app = Mock(config={"EVALUATOR_URL": "http://evaluator:3000"})
        import requests
        with patch("jobs.requests.post", side_effect=requests.ConnectionError("closed")) as post, patch("jobs.time.sleep"):
            with self.assertRaises(requests.ConnectionError):
                request_evaluation(app, {"urls": ["https://example.com"]})
        self.assertEqual(post.call_count, 3)


class FrozenEvaluationReuseTests(unittest.TestCase):
    def setUp(self):
        self.database = sqlite3.connect(':memory:')
        self.addCleanup(self.database.close)
        self.database.row_factory = sqlite3.Row
        self.database.executescript("""
            CREATE TABLE experiments (
                id INTEGER PRIMARY KEY, evaluation_signature TEXT,
                source_type TEXT, axe_include_best_practices INTEGER, project_id INTEGER DEFAULT 1
            );
            CREATE TABLE experiment_results (
                id INTEGER PRIMARY KEY, experiment_id INTEGER, normalized_url TEXT,
                url TEXT, status TEXT, evaluated_at TEXT, created_at TEXT,
                source_snapshot_path TEXT, screenshot_path TEXT
            );
            INSERT INTO experiments VALUES (1, 'matching', 'url', 0, 1);
            INSERT INTO experiments VALUES (2, 'different', 'url', 0, 1);
            INSERT INTO experiments VALUES (3, 'matching', 'url', 1, 1);
            INSERT INTO experiments VALUES (4, 'matching', 'local_html', 0, 1);
            INSERT INTO experiments VALUES (9, 'matching', 'url', 0, 1);
            INSERT INTO experiments VALUES (5, 'matching', 'url', 0, 2);
        """)
        self.query = self.database.cursor()
        self.cursor = Mock()
        self.cursor.execute.side_effect = lambda sql, values: self.query.execute(sql.replace('%s', '?'), values)
        self.cursor.fetchone.side_effect = self.fetchone
        self.cursor.fetchall.side_effect = lambda: [dict(row) for row in self.query.fetchall()]
        self.experiment = {'id': 9, 'reuse_cached_results': True,
                           'evaluation_signature': 'matching', 'axe_include_best_practices': False}

    def fetchone(self):
        row = self.query.fetchone()
        return dict(row) if row else None

    def add_result(self, ident, experiment=1, status='completed', url='https://example.org/',
                   snapshot='/results/raw/experiment_1/source.html',
                   screenshot='/results/raw/experiment_1/page.jpg'):
        self.database.execute(
            'INSERT INTO experiment_results VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)',
            (ident, experiment, url, url, status, f'2026-10-{ident:02d}',
             f'2026-10-{ident:02d}', snapshot, screenshot),
        )

    def test_reuse_selects_latest_compatible_completed_web_capture(self):
        self.add_result(1)
        self.add_result(2)
        self.add_result(3, experiment=2)
        self.add_result(4, experiment=3)
        self.add_result(5, experiment=4)
        self.add_result(6, status='failed')
        self.add_result(7, url='https://other.org/')
        self.add_result(8, experiment=9)
        self.add_result(10, experiment=5)  # the newest, but in another project
        url = 'https://EXAMPLE.org:443/#section'
        with patch('jobs.Path.is_file', return_value=True), patch('jobs.clone_result', return_value=81) as clone:
            self.assertEqual(reuse_frozen_evaluation(self.cursor, self.experiment, url), 81)
        source = clone.call_args.args[1]
        self.assertEqual(source['id'], 2)
        self.assertEqual(source['url'], url)
        self.assertEqual(source['evaluated_at'], '2026-10-02')
        self.assertEqual(clone.call_args.args[2:], (9, 'cache'))
        original = self.database.execute('SELECT url FROM experiment_results WHERE id=2').fetchone()
        self.assertEqual(original['url'], 'https://example.org/')

    def test_disabled_reuse_or_missing_signature_never_looks_up_an_old_result(self):
        for values in ({'reuse_cached_results': False}, {'evaluation_signature': None}):
            with self.subTest(values=values):
                self.assertIsNone(reuse_frozen_evaluation(self.cursor, dict(self.experiment, **values), 'https://example.org/'))
        self.cursor.execute.assert_not_called()

    def test_missing_or_unavailable_html_falls_back_to_fresh_capture(self):
        for snapshot in (None, '/tmp/unrelated.html', '/results/raw/experiment_1/missing.html'):
            self.database.execute('DELETE FROM experiment_results')
            self.add_result(1, snapshot=snapshot)
            with self.subTest(snapshot=snapshot), patch('jobs.Path.is_file', return_value=False), patch('jobs.clone_result') as clone:
                self.assertIsNone(reuse_frozen_evaluation(self.cursor, self.experiment, 'https://example.org/'))
            clone.assert_not_called()

    def test_incomplete_frozen_evidence_is_skipped_for_an_older_complete_capture(self):
        import json, tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as temporary:
            raw = Path(temporary)

            def capture(name, resources=True, segment=True):
                folder = raw / name; folder.mkdir()
                (folder / 'source.html').write_text('<html></html>')
                shot = folder / 'page.jpg'; shot.write_bytes(b'jpg')
                if resources:
                    Path(f'{shot}.resources.json').write_text('{}')
                part = folder / 'part.jpg'
                if segment:
                    part.write_bytes(b'jpg')
                Path(f'{shot}.segments.json').write_text(json.dumps({'segments': [{'path': str(part)}]}))
                return {'snapshot': str(folder / 'source.html'), 'screenshot': str(shot)}

            self.add_result(1, **capture('complete'))
            self.add_result(2, **capture('no_segment', segment=False))
            self.add_result(3, **capture('no_resources', resources=False))
            self.add_result(4, snapshot=str(raw / 'deleted.html'), screenshot=str(raw / 'deleted.jpg'))
            with patch('jobs.clone_result', return_value=81) as clone:
                self.assertEqual(reuse_frozen_evaluation(self.cursor, self.experiment, 'https://example.org/',
                                                         raw_root=temporary), 81)
            self.assertEqual(clone.call_args.args[1]['id'], 1)

    def test_no_complete_capture_means_a_live_capture(self):
        import tempfile
        with tempfile.TemporaryDirectory() as temporary:
            self.add_result(1, snapshot=f'{temporary}/gone.html', screenshot=f'{temporary}/gone.jpg')
            with patch('jobs.clone_result') as clone:
                self.assertIsNone(reuse_frozen_evaluation(self.cursor, self.experiment, 'https://example.org/',
                                                          raw_root=temporary))
            clone.assert_not_called()

    def test_incompatible_results_are_not_copied(self):
        self.add_result(1, experiment=2)
        self.add_result(2, experiment=3)
        with patch('jobs.clone_result') as clone:
            self.assertIsNone(reuse_frozen_evaluation(self.cursor, self.experiment, 'https://example.org/'))
        clone.assert_not_called()

    def test_worker_uses_a_frozen_result_without_requesting_the_live_page(self):
        from contextlib import nullcontext
        for reused in (81, None):
            cursor = Mock()
            cursor.fetchone.side_effect = [
                dict(self.experiment, status='queued', urls='https://example.org/'),
                {'status': 'running'}, {'status': 'running'}, {'total': 0},
            ]
            cursor.fetchall.return_value = []
            connection = Mock()
            connection.cursor.return_value = cursor
            app = Mock()
            app.app_context.return_value = nullcontext()
            with self.subTest(reused=reused), patch('jobs.get_settings', return_value={'app_timezone': 'UTC'}), patch('jobs.evaluator_runtime_config', return_value={}), patch('jobs.get_connection', return_value=connection), patch('jobs.reuse_frozen_evaluation', return_value=reused), patch('jobs.request_evaluation', return_value={'results': [{'url': 'https://example.org/', 'status': 'completed'}]}) as evaluate, patch('jobs.store_result') as store:
                process_experiment(app, 9)
            self.assertEqual(evaluate.call_count, int(reused is None))
            self.assertEqual(store.call_count, int(reused is None))

    def acquire(self, outcomes, source_type='url', status='queued', rowcount=1):
        from contextlib import nullcontext
        cursor = Mock(rowcount=rowcount)
        cursor.fetchone.side_effect = [
            dict(self.experiment, status=status, urls='https://example.org/', source_type=source_type),
            {'status': 'running'}, {'status': 'running'}, {'total': 0},
        ]
        cursor.fetchall.return_value = []
        connection = Mock()
        connection.cursor.return_value = cursor
        app = Mock()
        app.app_context.return_value = nullcontext()
        replies = [{'results': [{'url': 'https://example.org/', 'status': status,
                                 'source_snapshot_path': '/results/raw/page.html'}]} for status in outcomes]
        with patch('jobs.get_settings', return_value={'app_timezone': 'UTC'}), patch('jobs.evaluator_runtime_config', return_value={}), \
                patch('jobs.get_connection', return_value=connection), patch('jobs.reuse_frozen_evaluation', return_value=None), \
                patch('jobs.begin_tranco_attempt', return_value=1), patch('jobs.finish_tranco_attempt'), \
                patch('jobs.advance_tranco_recovery', return_value=False), \
                patch('jobs.request_evaluation', side_effect=replies) as evaluate, \
                patch('accessibility_taxonomy.inventory.discard_acquired') as self.discard, \
                patch('jobs.store_result', side_effect=[70, 71]):
            process_experiment(app, 9)
        deleted = [call.args[1] for call in cursor.execute.call_args_list
                   if call.args[0].startswith('DELETE FROM experiment_results')]
        return evaluate.call_count, deleted

    def test_an_evaluation_left_running_by_a_stopped_worker_continues(self):
        # MySQL reports no changed row for it: the worker skipped the evaluation every two seconds, forever.
        self.assertEqual(self.acquire(['completed'], status='running', rowcount=0)[0], 1)
        self.assertEqual(self.acquire([], status='queued', rowcount=0)[0], 0)

    def test_a_failed_acquisition_is_tried_once_more_and_only_the_last_is_kept(self):
        self.assertEqual(self.acquire(['failed', 'completed']), (2, [(70,)]))
        self.assertEqual(self.acquire(['failed', 'failed']), (2, [(70,)]))
        self.assertEqual(self.acquire(['completed']), (1, []))

    def test_a_stored_failure_returns_its_row_so_the_retry_can_remove_it(self):
        from jobs import store_result
        cursor = Mock(lastrowid=516)
        cursor.execute.side_effect = lambda sql, _values: setattr(
            cursor, 'lastrowid', 516 if 'INSERT' in sql else 0)  # as MySQL after an UPDATE
        for extra in ({}, {'failure_kind': 'timeout', 'retryable': True}):
            self.assertEqual(store_result(cursor, 9, {'url': 'https://example.org/', 'status': 'failed'} | extra, None), 516)

    def test_the_census_of_the_discarded_attempt_is_removed(self):
        # interia.pl: the repeated attempt found the census of the first one and
        # the whole experiment stopped, leaving the next page unprocessed.
        self.acquire(['failed', 'completed'])
        self.discard.assert_called_once_with('/results/raw/page.html')
        self.acquire(['completed'])
        self.discard.assert_not_called()

    def test_tranco_replaces_a_failed_page_instead_of_repeating_it(self):
        self.assertEqual(self.acquire(['failed'], 'tranco'), (1, []))

    def acquire_several(self, urls, verify, **experiment):
        """acquire_pages with the real scheduling; the evaluator and the verifier are doubles."""
        import threading, time
        from contextlib import nullcontext
        from jobs import acquire_pages
        log, live, peak, lock = [], [0], [0], threading.Lock()

        def evaluate(_app, payload):
            with lock:
                live[0] += 1; peak[0] = max(peak[0], live[0]); log.append(('acquire', payload['urls'][0]))
            time.sleep(0.05)
            with lock:
                live[0] -= 1
            return {'results': [{'url': payload['urls'][0], 'status': 'completed'}], 'environment': {'node': '1'}}

        def verified(_cursor, _experiment, _urls, _result, item):
            verify(item, log)
        app = Mock(); app.app_context.side_effect = lambda: nullcontext()
        connections = []

        def connect():
            connection = Mock(); connection.cursor.return_value.fetchone.return_value = {'status': 'running'}
            connections.append(connection)
            return connection
        main = connect(); environment = {}
        row = dict(self.experiment, id=9, source_type='url', verify_acquisitions=1) | experiment
        with patch('jobs.get_settings', return_value={'app_timezone': 'UTC'}), patch('jobs.get_connection', side_effect=connect), \
                patch('jobs.reuse_frozen_evaluation', return_value=None), patch('jobs.request_evaluation', side_effect=evaluate), \
                patch('jobs.begin_tranco_attempt', return_value=1), patch('jobs.finish_tranco_attempt'), \
                patch('accessibility_taxonomy.inventory.discard_acquired'), \
                patch('jobs.store_result', return_value=70), patch('jobs.verify_acquired_result', side_effect=verified):
            done = acquire_pages(app, main, main.cursor(), row, urls, urls, {}, {}, environment)
        self.assertEqual(peak[0], 1, 'only one live page at a time')
        for connection in connections[1:]:
            connection.close.assert_called_once()
        return done, log, environment

    def test_the_next_page_is_acquired_while_the_previous_one_is_verified(self):
        import threading
        second = threading.Event()

        def verify(item, log):
            if item['url'] == 'b':
                second.set()
            else:
                # Ends only because b is acquired and verified in the meantime.
                self.assertTrue(second.wait(5))
        done, log, environment = self.acquire_several(['a', 'b'], verify)
        self.assertTrue(done)
        self.assertEqual(log, [('acquire', 'a'), ('acquire', 'b')])
        self.assertEqual(environment, {'node': '1'})

    def test_a_rejected_page_is_acquired_again_and_the_others_continue(self):
        def verify(item, log):
            if item['url'] == 'a' and log.count(('acquire', 'a')) == 1:
                item['status'] = 'failed'
        done, log, _environment = self.acquire_several(['a', 'b', 'c'], verify)
        self.assertTrue(done)
        self.assertEqual(sorted(log), [('acquire', 'a'), ('acquire', 'a'), ('acquire', 'b'), ('acquire', 'c')])

    def test_tranco_pages_are_verified_before_the_next_one_is_acquired(self):
        def verify(item, log):
            log.append(('verified', item['url']))
        _done, log, _environment = self.acquire_several(['a', 'b'], verify, source_type='tranco')
        self.assertEqual(log, [('acquire', 'a'), ('verified', 'a'), ('acquire', 'b'), ('verified', 'b')])

    def test_a_programming_error_stops_the_evaluation(self):
        def verify(item, log):
            raise RuntimeError('broken')
        with self.assertRaises(RuntimeError):
            self.acquire_several(['a', 'b', 'c', 'd'], verify)


if __name__ == "__main__":
    unittest.main()
