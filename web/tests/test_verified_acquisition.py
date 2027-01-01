"""Acquisition campaign contracts; budgets, models and URLs are synthetic."""
import tempfile
import unittest

from harness import verified_acquisition as acquisition
from harness.contracts import ContractError
from harness.decision_models import DEFINITIONS
from harness.store import Store

RUNTIME = {'source_files': {'fixture.js': 'unchanged'}, 'browser': 'synthetic'}


class VerifiedAcquisitionTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.store = Store(self.temporary.name)
        self.value = {'name': 'Synthetic pilot', 'study_id': 'synthetic-acquisition', 'seed': '1',
            'authorization_reference': 'synthetic fixture, no real authorization', 'campaign_cost_limit': 5,
            'budget_group': {'id': 'synthetic-data', 'stage': 'acquisition', 'total_usd': 5,
                             'stage_limits': {'acquisition': 5}},
            'capture_verifier': dict(DEFINITIONS[0]), 'category_review_model': dict(DEFINITIONS[0]),
            'repair_budget': {'max_cost_usd': 5, 'max_seconds': 600, 'max_calls': 4, 'max_output_tokens': 256},
            'review_budget': {'max_cost_usd': 5, 'max_seconds': 600, 'max_calls': 4, 'max_output_tokens': 256},
            'candidates': [{'candidate_id': 'candidate-1', 'url': 'https://fixture.example/', 'rank': 2, 'segment': 'S1'}]}

    def freeze(self):
        return acquisition.freeze(self.store, self.value, RUNTIME, 'synthetic-pilot')

    def test_freeze_dispatches_nothing_and_idempotently_reuses_manifest(self):
        first = self.freeze()
        second = self.freeze()
        self.assertEqual(first, second)
        self.assertEqual(self.store.list('run'), [])
        self.assertEqual(first['data']['workers'], [])
        self.assertEqual(first['data']['conditions'], [])

    def test_changed_frozen_configuration_cannot_reuse_campaign_id(self):
        self.freeze()
        self.value['campaign_cost_limit'] = 4
        with self.assertRaises(ValueError):
            self.freeze()

    def test_partial_or_wrong_budget_and_generator_settings_are_rejected(self):
        for change in ({'budget_group': None}, {'campaign_cost_limit': 6}, {'conditions': [{'id': 'P5'}]},
                       {'capture_verifier': None}, {'category_review_model': None}):
            with self.subTest(change=change), self.assertRaises(ContractError):
                acquisition.freeze(self.store, dict(self.value, **change), RUNTIME, 'invalid')

    def test_generic_worker_cannot_launch_acquisition_as_remediation(self):
        from harness.engine import launch
        campaign = self.freeze()
        with self.assertRaisesRegex(ContractError, 'acquisition adapter'):
            launch(self.store, campaign['id'])
        self.assertEqual(self.store.checkpoint(campaign['id'])[0]['status'], 'externally_managed')

    def test_duplicate_candidates_are_rejected(self):
        self.value['candidates'] *= 2
        with self.assertRaises(ContractError):
            acquisition.freeze(self.store, self.value, RUNTIME, 'another')


if __name__ == '__main__':
    unittest.main()
