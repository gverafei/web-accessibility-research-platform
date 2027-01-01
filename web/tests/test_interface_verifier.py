"""Interface verification with simulated answers."""
import json
import unittest

from harness.contracts import ContractError
from harness import interface_verifier as mx


class Store:
    def __init__(self, blobs=None):
        self.blobs = blobs or {}

    def get(self, ident):
        return {'id': ident, 'data': {'media_type': 'image/png'}}

    def read_blob(self, ident):
        return self.blobs.get(ident, b'png')


class Providers:
    """Answers by stage: policy(key, name) -> choice; records every request."""
    def __init__(self, policy=None, failures=()):
        self.policy = policy or (lambda key, name: 'meets')
        self.failures = list(failures)
        self.calls = []

    def decisions(self, run, role, key, state, questions, *, model, image_parts, image_labels):
        self.calls.append({'key': key, 'questions': questions, 'images': len(image_parts), 'labels': image_labels})
        if self.failures:
            failure = self.failures.pop(0)
            if isinstance(failure, Exception):
                raise failure
            return failure
        return {q['name']: {'type': 'choice', 'choice': self.policy(key, q['name']),
                            'probabilities': [{'value': 'material_defect', 'probability': 0.9}]}
                for q in questions}


def segments(prefix, count, width=1920, height=1080):
    return [{'artifact_id': '%s%d' % (prefix, i), 'x': 0, 'y': i * height, 'width': width, 'height': height}
            for i in range(count)]


def case(count=4, replay=False):
    store = Store({'target-manifest': json.dumps({'segments': segments('t', count)}).encode(),
                   'replay-manifest': json.dumps({'segments': segments('p', count)}).encode()})
    capture = {'data': {'screenshot_segments': {'segments': segments('r', count), 'complete': True}}}
    audit = {'data': {'artifacts': {'segments': 'target-manifest'}}}
    original = {'data': {'artifacts': {'segments': 'replay-manifest'}}} if replay else None
    return store, capture, audit, original


def run(providers, category='acquired', count=4, replay=False):
    store, capture, audit, original = case(count, replay)
    return mx.verify_interface(store, providers, 'run', 'check', capture, audit, category,
                               {'model': 'openai/gpt-6-luna-decisions'}, original_audit=original)


class InterfaceVerifierTests(unittest.TestCase):
    def test_all_windows_meeting_the_contract_admit_with_one_call_each(self):
        providers = Providers()
        result = run(providers, count=4)
        self.assertEqual(result['status'], 'admitted')
        self.assertEqual(len(result['windows']), 2)
        self.assertEqual(result['calls'], 2)
        # Two reference and two target views per window, interleaved.
        self.assertEqual([c['images'] for c in providers.calls], [4, 4])
        # Source validity is asked only in the window holding the start of an acquired page
        # (windows run in parallel, so calls are looked up by key, not by order).
        names = {c['key']: {q['name'] for q in c['questions']} for c in providers.calls}
        self.assertIn('source_validity', names['check:w1:assessment'])
        self.assertNotIn('source_validity', names['check:w2:assessment'])

    def test_a_defect_needs_confirmation_in_context(self):
        confirmed = run(Providers(lambda key, name: 'material_defect' if name == 'controls' and ':w2:' in key else 'meets'))
        self.assertEqual(confirmed['status'], 'rejected')
        self.assertEqual(confirmed['defective_dimensions'], ['controls'])
        self.assertEqual(confirmed['blocking_confidence'], 0.9)
        self.assertIn('2 of 2 windows', confirmed['rationale'])

        overturned = run(Providers(lambda key, name: 'material_defect'
                                   if name == 'controls' and key.endswith(':w2:assessment') else 'meets'))
        self.assertEqual(overturned['status'], 'admitted')
        self.assertEqual(overturned['windows'][1]['assessment']['controls'], 'material_defect')

    def test_insufficient_evidence_gets_one_final_round_without_that_option(self):
        providers = Providers(lambda key, name: 'insufficient' if key.endswith(':w1:assessment') else 'meets')
        result = run(providers, count=2)
        self.assertEqual(result['status'], 'admitted')
        self.assertTrue(result['windows'][0]['recovered'])
        recovery = providers.calls[-1]['questions'][0]
        self.assertNotIn('insufficient', {c['value'] for c in recovery['choices']})

    def test_a_difference_also_present_in_the_replay_is_attributed_to_the_instrument(self):
        def policy(key, name):
            if name != 'presentation':
                return 'meets'
            return 'meets' if key.endswith(':attribution') else 'material_defect'
        result = run(Providers(policy), category='patched', count=2, replay=True)
        self.assertEqual(result['status'], 'admitted')
        self.assertEqual(result['instrument_windows'], [1])
        self.assertEqual(result['replay_views'], 2)

    def test_generated_pages_reject_presentation_only_when_its_impact_is_material(self):
        def policy(impact):
            return lambda key, name: (impact if name == 'visual_impact' else
                                      'material_defect' if name == 'presentation' else 'meets')
        self.assertEqual(run(Providers(policy('non_material')), category='generated', count=2)['status'], 'admitted')
        rejected = run(Providers(policy('material')), category='generated', count=2)
        self.assertEqual(rejected['status'], 'rejected')
        self.assertEqual(rejected['presentation_impact'], 'material')

    def test_transient_errors_and_refusals_are_asked_again_under_new_keys(self):
        providers = Providers(failures=[ContractError('Provider returned HTTP 503 Service Unavailable'),
                                        {'content_fidelity': {'type': 'refusal'}}])
        result = run(providers, count=2)
        self.assertEqual(result['status'], 'admitted')
        self.assertEqual([c['key'] for c in providers.calls],
                         ['check:w1:assessment', 'check:w1:assessment:retry1', 'check:w1:assessment:retry2'])

    def test_persistent_refusal_is_not_evidence_about_the_page(self):
        refusal = {'content_fidelity': {'type': 'refusal'}}
        with self.assertRaisesRegex(ContractError, 'refused or incomplete'):
            run(Providers(failures=[refusal] * 3), count=2)

    def test_missing_coverage_needs_review_without_calling_the_model(self):
        providers = Providers()
        store, capture, audit, _ = case(2)
        audit = {'data': {'artifacts': {}}}
        result = mx.verify_interface(store, providers, 'run', 'check', capture, audit, 'acquired', {'model': 'm'})
        self.assertEqual(result['status'], 'review_required')
        self.assertEqual(providers.calls, [])

    def test_single_screenshot_fallback_uses_the_recorded_screen_size(self):
        capture = {'data': {'screenshot_id': 'shot', 'viewport': {'width': 1366, 'height': 768}}}
        audit = {'data': {'artifacts': {'screenshot': 'target'}, 'environment': {'viewport': {'width': 1366, 'height': 768}}}}
        reference, target = mx.recorded_views(Store(), capture, audit)
        self.assertEqual((reference[0]['width'], reference[0]['height']), (1366, 768))
        self.assertEqual((target[0]['width'], target[0]['height']), (1366, 768))
        reference, _ = mx.recorded_views(Store(), {'data': {'screenshot_id': 'shot'}}, audit)
        self.assertEqual((reference[0]['width'], reference[0]['height']), (1920, 1080))

    def test_unknown_category_is_refused(self):
        with self.assertRaises(ContractError):
            run(Providers(), category='unknown')


if __name__ == '__main__':
    unittest.main()
