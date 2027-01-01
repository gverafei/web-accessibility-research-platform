"""Study options (off by default) and simultaneous runs of one page."""
import threading
import time
import unittest
from unittest.mock import patch

import test_slider_bridge as fixture
from harness.contracts import ContractError
from harness.decision_models import DEFINITIONS
from harness.engine import create_campaign
from harness.remediation_bridge import REVIEW_OFF, configure
from werkzeug.datastructures import MultiDict
from workspace_pipeline import submission_values

HTML = fixture.HTML


class StudyOptionTests(unittest.TestCase):
    setUp = fixture.BridgeTests.setUp
    bridge = fixture.BridgeTests.bridge

    def configured(self, level='1', **options):
        group = {'id': 'study-options', 'stage': 'remediation', 'total_usd': 30, 'stage_limits': {'remediation': 30}}
        values = {'harness_corpus': self.corpus['id'], 'preservation_level': level, 'harness_budget_group': group['id'],
                  'harness_verifier': 'cheap', 'max_cost_usd': '1', 'max_execution_seconds': '900',
                  'max_iterations': '1', 'max_axe': '5', 'min_lighthouse': '90', **options}
        with patch('remediation_model_choices.model_choices', return_value=self.workers), \
             patch('harness.remediation_bridge.options', return_value={'corpora': [{'id': self.corpus['id']}], 'groups': [group]}), \
             patch('harness.decision_models.capture_choices', return_value=[self.workers[0]]), \
             patch('harness.decision_models.catalogue', return_value=DEFINITIONS):
            made = configure(self.store, {}, {'id': 7, 'url': 'https://heldout.example/'}, self.workers[0], values)
        return self.store.get(made['campaign_id'])['data']

    def reject_replay(self):
        return patch.object(fixture.Environment, 'replay_check', side_effect=lambda *a, **k: self.store.append(
            'replay_admission', {'status': 'rejected', 'reasons': ['blank']}, a[2], a[3]))

    def test_runs_without_the_options_keep_their_manifest(self):
        plain = self.configured()
        self.assertNotIn('source_review_mode', plain)
        self.assertNotIn('accessibility_review', plain)
        self.assertNotIn('interface_verification', plain)
        self.assertEqual(self.configured(skip_interface_verification='on')['interface_verification'], 'off')
        self.assertNotIn('candidate_image_sizes', plain)
        chosen = self.configured(record_source_verdict='on', skip_accessibility_review='on')
        self.assertEqual((chosen['source_review_mode'], chosen['accessibility_review']), ('record-only', 'off'))
        self.assertEqual(self.configured(use_captured_image_sizes='on')['candidate_image_sizes'], 'captured')
        from harness.verified_cache import method_identity
        added = set(method_identity(chosen)) - set(method_identity(plain))
        self.assertEqual(added, {'source_review_mode', 'accessibility_review'})

    def test_adaptive_policy_needs_the_review(self):
        with self.assertRaisesRegex(ContractError, 'P5'):
            self.configured(level='4', skip_accessibility_review='on')

    def test_unknown_values_are_rejected(self):
        for key in ('source_review_mode', 'accessibility_review', 'interface_verification', 'candidate_image_sizes'):
            with self.subTest(key=key), self.assertRaises(ContractError):
                create_campaign(self.store, dict(self.manifest, **{key: 'on'}))

    def test_form_leaves_the_options_out_unless_chosen(self):
        available = {'corpora': [{'id': 'corpus'}], 'verifiers': [{'id': 'verifier'}], 'decisions': []}
        form = MultiDict(dict(urls='https://example.org/', strategy='P2', selected_model='worker', max_cost_usd='0.25',
                              max_iterations='1', max_execution_seconds='900', harness_corpus='corpus',
                              harness_verifier='verifier'))
        settings = {'app_timezone': 'UTC', 'axe_standard': 'wcag22aa'}
        with patch('workspace_pipeline.model_choice', return_value={'id': 'worker'}):
            values = submission_values(form, settings, available)['values']
            self.assertFalse({'record_source_verdict', 'skip_accessibility_review', 'skip_interface_verification', 'use_captured_image_sizes'} & set(values))
            form['record_source_verdict'] = form['skip_accessibility_review'] = 'on'
            values = submission_values(form, settings, available)['values']
            self.assertEqual((values['record_source_verdict'], values['skip_accessibility_review']), ('on', 'on'))
            form['strategy'] = 'P5'
            with self.assertRaisesRegex(ValueError, 'P5'):
                submission_values(form, settings, available)

    def test_a_rejected_original_is_recorded_and_the_run_continues_only_when_asked(self):
        with self.reject_replay(), self.assertRaisesRegex(ValueError, 'blocked repair'):
            self.bridge()

    def test_record_only_keeps_the_rejection_and_prepares_the_page(self):
        self.manifest['source_review_mode'] = 'record-only'
        with self.reject_replay(), patch('harness.source_recovery.recover', side_effect=lambda s, e, c, src, b, k, *a, **kw: (c, src, b, k)) as recover:
            bridge = self.bridge()
        self.assertFalse(any(call.kwargs.get('verification') for call in recover.call_args_list))
        self.assertEqual(bridge.source_verdict, 'rejected')
        verdict = self.store.get(bridge.page['data']['verification_id'])
        self.assertEqual(verdict['data']['status'], 'rejected')

    def test_without_the_interface_check_no_model_looks_at_the_page(self):
        self.manifest['interface_verification'] = 'off'
        with patch('harness.interface_verifier.verify_interface') as check:
            bridge = self.bridge()
        check.assert_not_called()
        record = self.store.get(bridge.page['data']['verification_id'])
        self.assertTrue(record['id'].endswith('-unchecked'))
        self.assertEqual((record['data']['status'], record['data']['interface_verification'], record['data']['model']), ('admitted', 'off', None))

    def test_deterministic_checks_still_reject_without_the_interface_check(self):
        self.manifest['interface_verification'] = 'off'
        with self.reject_replay(), self.assertRaisesRegex(ValueError, 'blocked repair'):
            self.bridge()

    def test_the_verdict_of_the_acquisition_stands(self):
        earlier = self.store.append('evidence_verification', {'status': 'admitted', 'rationale': 'It met the contract.',
            'version': 'earlier', 'model': self.manifest['capture_verifier']}, 'acquisition', 'acquired-verification')
        self.sql_extra = {'source_verification_id': earlier['id']}
        with patch('harness.interface_verifier.verify_interface') as check:
            bridge = self.bridge()
        check.assert_not_called()
        record = self.store.get(bridge.page['data']['verification_id'])['data']
        self.assertEqual((record['status'], record['acquisition_verification_id']), ('admitted', earlier['id']))
        self.assertEqual(self.session.requests, [])

    def test_a_verdict_on_the_rebuilt_copy_does_not_admit_the_first_one(self):
        earlier = self.store.append('evidence_verification', {'status': 'admitted', 'rationale': 'x',
            'model': self.manifest['capture_verifier']}, 'acquisition', 'acquired-rendered-context-verification')
        self.sql_extra = {'source_verification_id': earlier['id']}
        self.bridge()
        self.assertTrue(self.session.requests)

    def test_a_replay_that_fails_now_still_stops_an_admitted_acquisition(self):
        earlier = self.store.append('evidence_verification', {'status': 'admitted', 'rationale': 'x',
            'model': self.manifest['capture_verifier']}, 'acquisition', 'acquired-verification')
        self.sql_extra = {'source_verification_id': earlier['id']}
        with self.reject_replay(), self.assertRaisesRegex(ValueError, 'blocked repair'):
            self.bridge()

    def test_run_finishes_without_the_review(self):
        self.manifest['accessibility_review'] = 'off'
        bridge = self.bridge()
        with patch('accessibility_taxonomy.assessment.measure_pair') as review:
            result = bridge.finish('fixture')
        review.assert_not_called()
        self.assertEqual(result['taxonomy_measurement']['status'], 'not_assessed')
        self.assertEqual(result['taxonomy_measurement']['errors'], [REVIEW_OFF])
        self.assertEqual(bridge.state['status'], 'completed')

    def test_a_measurement_failure_is_not_hidden_by_the_option(self):
        self.manifest['accessibility_review'] = 'off'
        bridge = self.bridge()
        with self.assertRaisesRegex(ValueError, 'evaluator stopped'):
            bridge.finish('fixture', measurement_failure='evaluator stopped')


class SimultaneousRunTests(unittest.TestCase):
    setUp = fixture.BridgeTests.setUp

    def test_two_runs_of_one_page_prepare_it_one_after_the_other(self):
        from harness.remediation_bridge import Bridge
        active, most, errors, guard = 0, [], [], threading.Lock()

        def prepare(bridge, *arguments):
            nonlocal active
            with guard:
                active += 1
                most.append(active)
            time.sleep(.1)
            with guard:
                active -= 1

        def start(page):
            bridge = Bridge.__new__(Bridge)
            bridge.store = self.store
            try:
                bridge.prepare(page, page, str(self.screenshot), 'unused')
            except Exception as error:  # noqa: BLE001 - reported by the assertion below
                errors.append(error)

        with patch.object(Bridge, '_prepare', prepare):
            for pages, expected in (((HTML, HTML), 1), ((HTML, HTML + '<!-- other page -->'), 2)):
                most.clear()
                threads = [threading.Thread(target=start, args=(page,)) for page in pages]
                [thread.start() for thread in threads]
                [thread.join() for thread in threads]
                self.assertEqual((errors, max(most)), ([], expected))


if __name__ == '__main__':
    unittest.main()
