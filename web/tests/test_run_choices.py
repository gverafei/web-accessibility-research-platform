"""Per-run choices: decision model, screen size and parallel acquisitions."""
import copy
import json
import threading
import time
import unittest
from unittest.mock import MagicMock, patch

from werkzeug.datastructures import MultiDict

from harness import decision_models
from harness.contracts import ContractError, validate_manifest
from harness.environment import Environment
from remediation_concurrency import acquisition_limit, validate_acquisition_concurrency
from remediation_queue import AcquisitionQueue
from workspace_pipeline import submission_values
import test_harness


class DecisionModelChoiceTests(unittest.TestCase):
    def test_enabled_models_other_than_luna_stay_selectable(self):
        catalogue = [dict(item, enabled=True, is_default=item['model'] == 'openai/gpt-6-luna-decisions')
                     for item in decision_models.DEFINITIONS]
        settings = {decision_models.CATALOG_SETTING: json.dumps(catalogue)}
        choices = decision_models.decision_choices(settings)
        self.assertEqual({item['model'] for item in choices},
                         {item['model'] for item in decision_models.DEFINITIONS})
        self.assertEqual(sum(bool(item['is_default']) for item in choices), 1)

    def test_submission_keeps_the_chosen_decision_model(self):
        options = {'corpora': [{'id': 'corpus'}], 'verifiers': [{'id': 'verifier'}],
                   'decisions': [{'id': 'luna', 'is_default': True}, {'id': 'jev', 'is_default': False}]}
        form = MultiDict(dict(urls='https://example.org/', strategy='P5', selected_model='worker',
                              max_cost_usd='0.25', max_iterations='5', max_execution_seconds='900',
                              harness_corpus='corpus', harness_verifier='verifier'))
        settings = {'app_timezone': 'UTC', 'axe_standard': 'wcag22aa'}
        with patch('workspace_pipeline.model_choice', return_value={'id': 'worker'}):
            self.assertEqual(submission_values(form, settings, options)['values']['harness_decision_model'], 'luna')
            form['harness_decision_model'] = 'jev'
            self.assertEqual(submission_values(form, settings, options)['values']['harness_decision_model'], 'jev')
            form['harness_decision_model'] = 'unknown'
            with self.assertRaisesRegex(ValueError, 'decision model'):
                submission_values(form, settings, options)


class ScreenSizeTests(unittest.TestCase):
    def setUp(self):
        fixture = test_harness.HarnessTest('test_secrets_not_in_manifest')
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.manifest = fixture.manifest

    def evaluator(self, value):
        manifest = copy.deepcopy(self.manifest)
        manifest['evaluator'] = value
        return validate_manifest(manifest)['evaluator']

    def test_default_size_keeps_the_previous_method_identity(self):
        self.assertEqual(self.evaluator({'axe_standard': 'wcag22aa', 'viewport': '1920x1080'}),
                         {'axe_standard': 'wcag22aa'})
        self.assertEqual(self.evaluator({'axe_standard': 'wcag21aa', 'viewport': '1366x768'}),
                         {'axe_standard': 'wcag21aa', 'viewport': '1366x768'})

    def test_the_window_of_the_published_studies_is_one_more_choice(self):
        self.assertEqual(self.evaluator({'axe_standard': 'wcag22aa', 'viewport': '1440x1000'})['viewport'], '1440x1000')

    def test_evaluator_names_are_accepted_and_unknown_sizes_rejected(self):
        for standard in ('wcag20a', 'wcag20aa', 'wcag22a'):
            self.assertEqual(self.evaluator({'axe_standard': standard})['axe_standard'], standard)
        self.assertEqual(self.evaluator({'axe_standard': 'wcag22aa', 'browser_identity': 'declared'})['browser_identity'], 'declared')
        self.assertEqual(self.evaluator({'axe_standard': 'wcag22aa', 'browser_identity': 'declared-pt'})['browser_identity'], 'declared-pt')
        self.assertNotIn('browser_identity', self.evaluator({'axe_standard': 'wcag22aa', 'browser_identity': ''}))
        with self.assertRaisesRegex(ContractError, 'browser identity'):
            self.evaluator({'axe_standard': 'wcag22aa', 'browser_identity': 'person'})
        with self.assertRaisesRegex(ContractError, 'screen size'):
            self.evaluator({'axe_standard': 'wcag22aa', 'viewport': '800x600'})

    def test_environment_sends_the_size_only_when_it_differs(self):
        session = MagicMock()
        session.post.return_value.status_code = 200
        session.post.return_value.json.return_value = {}
        environment = Environment(MagicMock(), session=session, evaluator='http://evaluator')
        environment.post('/harness/capture', {'url': 'https://example.org/'})
        self.assertNotIn('viewport', session.post.call_args.kwargs['json'])
        environment.viewport = '1280x720'
        environment.post('/harness/capture', {'url': 'https://example.org/'})
        self.assertEqual(session.post.call_args.kwargs['json']['viewport'], '1280x720')
        self.assertNotIn('browser_identity', session.post.call_args.kwargs['json'])
        environment.browser_identity = 'declared'
        environment.post('/harness/capture', {'url': 'https://example.org/'})
        self.assertEqual(session.post.call_args.kwargs['json']['browser_identity'], 'declared')


class ParallelAcquisitionTests(unittest.TestCase):
    def test_limit_defaults_to_one_and_validates(self):
        self.assertEqual(acquisition_limit({}), 1)
        self.assertEqual(acquisition_limit({'parallel_acquisitions': '3'}), 3)
        self.assertEqual(acquisition_limit({'parallel_acquisitions': '9'}), 1)
        with self.assertRaises(ValueError):
            validate_acquisition_concurrency('0')

    def test_queue_runs_up_to_the_limit_at_once(self):
        running, peak, lock = set(), [0], threading.Lock()
        release = threading.Event()

        def fake(app, experiment_id):
            with lock:
                running.add(experiment_id)
                peak[0] = max(peak[0], len(running))
            release.wait(2)
            with lock:
                running.discard(experiment_id)

        queue = AcquisitionQueue(MagicMock())
        self.addCleanup(queue.close)
        with patch('jobs.process_experiment', side_effect=fake):
            self.assertTrue(queue.dispatch([1, 2, 3, 4], 3))
            time.sleep(0.2)
            self.assertEqual(sorted(queue.active), [1, 2, 3])
            self.assertEqual(peak[0], 3)
            release.set()
            for _ in range(50):
                time.sleep(0.05)
                if not queue.dispatch([], 3):
                    break
            self.assertFalse(queue.active)


if __name__ == '__main__':
    unittest.main()
