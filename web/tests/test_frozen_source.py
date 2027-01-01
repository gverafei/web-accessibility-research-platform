"""Measurement and admission of a frozen page, with the real store and a synthetic evaluator."""
import hashlib
import tempfile
import threading
import unittest

from harness import frozen_source, source_repeatability
from harness.contracts import ContractError
from harness.store import Store

HTML = '<html lang="en"><head><title>Page</title></head><body><main><h1>Page</h1><p>' + 'Visible text. ' * 20 + '</p></main></body></html>'


class Environment:
    wait_sink = None

    def __init__(self, store, slots=1):
        self.store, self.audit_slots = store, slots
        self.audits, self.load = [], {'active': 0, 'peak': 0}  # Shared with the copy that repeats the audit.
        self.axe = lambda order: 3
        self.status = lambda ident: 'completed'
        self.reasons = lambda ident: []
        self.lock, self.both = threading.Lock(), threading.Event()

    def runtime(self):
        return {'source_files': {'fixture.js': 'same'}}

    def audit(self, capture, source, campaign, ident, config):
        with self.lock:
            self.audits.append(ident)
            order = len(self.audits)
            self.load['active'] += 1
            self.load['peak'] = max(self.load.values())
            if self.load['active'] == 2:
                self.both.set()
        if self.audit_slots > 1 and order == 1:
            self.both.wait(2)
        with self.lock:
            self.load['active'] -= 1
        digest = hashlib.sha256(source.encode()).hexdigest()
        return self.store.append('audit', {'status': self.status(ident), 'axe': self.axe(ident), 'lighthouse': 90,
            'artifacts': {}, 'replay': {'manifest_sha256': 'm', 'input_document_sha256': digest,
            'rendered_document_sha256': digest, 'diagnostics': {'phase_evidence': {'stable': True, 'phases': [{'sha256': 'p'}]}}}},
            campaign, ident)

    def replay_check(self, capture, source, campaign, ident, audit):
        reasons = self.reasons(ident)
        return self.store.append('replay_admission', {'status': 'rejected' if reasons else 'admitted', 'reasons': reasons,
            'audit_id': audit['id'], 'capture_id': capture['id']}, campaign, ident)


class FrozenSourceTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.store = Store(temporary.name)
        blob = lambda text, kind: self.store.blob(text, kind, 'c', 'text/html')['id']
        self.capture = self.store.append('capture', {'rendered_id': blob(HTML, 'rendered_html'),
            'network_id': blob(HTML, 'network_html'), 'replay_source_id': blob(HTML, 'replay_source_html'),
            'captured_url': 'https://page.example/', 'visible': {'text': 'Visible text. ' * 20},
            'source_preparation': {'selection': {'selected': 'network_response'}},
            'native_control_reference': {'version': 'observed-native-control-state-v1', 'records': []}}, 'c', 'page-capture')

    def prepare(self, environment):
        found = frozen_source.measure(self.store, environment, self.capture, HTML, 'c', 'page', {})
        return frozen_source.repeat(self.store, environment, *found, 'c', 'page', {})

    def test_both_audits_run_together_when_there_is_room(self):
        for slots in (1, 2):
            with self.subTest(slots=slots):
                environment = Environment(self.store, slots)
                self.capture = self.store.append('capture', dict(self.capture['data'], n=slots), 'c', 'capture-' + str(slots))
                name = 'page-' + str(slots)
                found = frozen_source.measure(self.store, environment, self.capture, HTML, 'c', name, {})
                self.assertEqual(len(environment.audits), slots)
                *_, proof = frozen_source.repeat(self.store, environment, *found, 'c', name, {})
                self.assertEqual((environment.load['peak'], len(environment.audits)), (slots, 2))
                self.assertEqual(proof['data']['status'], 'admitted')
                self.assertEqual(proof['data']['audit_ids'], [name + '-audit', proof['id'] + '-audit'])

    def test_a_resumed_preparation_repeats_nothing(self):
        first = self.prepare(Environment(self.store, 2))
        again = Environment(self.store, 2)
        self.assertEqual([r['id'] for r in self.prepare(again) if isinstance(r, dict)], [r['id'] for r in first if isinstance(r, dict)])
        self.assertEqual(again.audits, [])

    def test_a_failed_repeat_alongside_is_repeated_by_the_verification(self):
        environment = Environment(self.store, 2)
        audit, failed = environment.audit, []

        def once_failing(capture, source, campaign, ident, config):
            if ident.startswith('source-repeatability') and not failed:
                failed.append(ident)
                environment.both.set()
                raise ContractError('Target crashed')
            return audit(capture, source, campaign, ident, config)
        environment.audit = once_failing
        self.assertEqual(self.prepare(environment)[-1]['data']['status'], 'admitted')
        self.assertEqual(len(failed), 1)

    def test_an_incomplete_audit_stops_before_any_comparison(self):
        environment = Environment(self.store)
        environment.status = lambda ident: 'failed'
        with self.assertRaisesRegex(ContractError, 'Instrument reproduction failed'):
            self.prepare(environment)
        self.assertEqual(self.store.list('replay_admission'), [])

    def test_measurements_that_do_not_repeat_try_the_rendered_page_and_then_stop(self):
        environment = Environment(self.store)
        environment.axe = lambda ident: len(environment.audits)
        with self.assertRaisesRegex(ContractError, 'not repeatable'):
            self.prepare(environment)
        self.assertEqual(len(environment.audits), 4)
        self.assertEqual(len(self.store.list('source_selection')), 1)

    def test_broken_media_uses_the_second_audit_only_if_it_passes(self):
        environment = Environment(self.store)
        environment.reasons = lambda ident: ['broken_visible_media'] if ident == 'page-replay' else []
        _, _, baseline, check = frozen_source.measure(self.store, environment, self.capture, HTML, 'c', 'page', {})
        self.assertEqual(check['data']['status'], 'admitted')
        self.assertEqual(check['data']['audit_id'], baseline['id'])
        self.assertTrue(baseline['id'].startswith('source-repeatability-'))

    def test_broken_media_in_both_audits_stays_rejected_and_other_reasons_are_not_repeated(self):
        for reasons, audits in ((['broken_visible_media'], 2), (['blank_page'], 1)):
            with self.subTest(reasons=reasons):
                self.setUp()
                environment = Environment(self.store)
                environment.reasons = lambda ident: reasons
                *_, check = frozen_source.measure(self.store, environment, self.capture, HTML, 'c', 'page', {})
                self.assertEqual((check['data']['status'], len(environment.audits)), ('rejected', audits))


if __name__ == '__main__':
    unittest.main()
