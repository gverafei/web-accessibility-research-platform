"""Transient gateway errors without usage are resent instead of blocking the run."""
import json
import unittest
from unittest.mock import patch

import test_harness
from harness.engine import create_campaign
from harness.providers import Providers, transient_error_without_usage


class TransientProviderRetryTests(unittest.TestCase):
    def setUp(self):
        fixture = test_harness.HarnessTest()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.store = fixture.store
        self.campaign = create_campaign(self.store, fixture.manifest)
        self.model = self.campaign['data']['workers'][0]
        self.session = test_harness.Session()
        self.body = {'model': self.model['model'], 'max_tokens': 128,
                     'messages': [{'role': 'user', 'content': 'Verify this'}]}

    def test_predicate_accepts_only_error_objects_without_usage(self):
        error = json.dumps({'error': {'message': 'HTTP 520', 'code': 520}})
        self.assertTrue(transient_error_without_usage(520, error))
        self.assertTrue(transient_error_without_usage(429, error))
        self.assertFalse(transient_error_without_usage(400, error))
        self.assertFalse(transient_error_without_usage(502, json.dumps({'error': {'code': 502}, 'usage': {'prompt_tokens': 3}})))
        self.assertFalse(transient_error_without_usage(500, 'not json'))

    def test_a_520_without_usage_is_resent_and_the_call_settles(self):
        original = self.session.post
        calls = []

        def post(url, **kwargs):
            calls.append(1)
            if len(calls) == 1:
                self.session.requests.append(kwargs['json'])

                class Response:
                    status_code = 520
                    text = json.dumps({'error': {'message': 'HTTP 520: error code: 520', 'code': 520}})
                return Response()
            return original(url, **kwargs)

        self.session.post = post
        provider = Providers(self.store, self.campaign['data'], self.campaign['id'], {}, self.session)
        with patch('harness.providers.time.sleep'):
            provider.dispatch('run', 'review', 'transient-key', self.model, self.body,
                              'https://fixture.invalid', 'fixture-secret')
        self.assertEqual(len(calls), 2)
        retry = self.store.list('provider_transient_retry', self.campaign['id'])[0]['data']
        self.assertEqual(retry['http_status'], 520)
        with self.store.connect() as db:
            row = db.execute("SELECT status,cost_status FROM calls WHERE logical_key='transient-key'").fetchone()
        self.assertEqual((row['status'], row['cost_status']), ('received', 'provider_reported'))

    def test_a_persistent_refusal_costs_nothing_and_does_not_block_later_calls(self):
        from harness.contracts import ContractError
        original = self.session.post

        class Refused:
            status_code = 400
            text = json.dumps({'error': {'message': 'This request requires moderation, and image moderation is not available', 'code': 400}})

        self.session.post = lambda url, **kwargs: Refused()
        provider = Providers(self.store, self.campaign['data'], self.campaign['id'], {}, self.session)
        with patch('harness.providers.time.sleep'), self.assertRaises(ContractError):
            provider.dispatch('run', 'review', 'refused-key', self.model, self.body, 'https://fixture.invalid', 'fixture-secret')
        row = provider.ledger.rows()[0]
        self.assertEqual((row['status'], row['cost_status'], row['cost']), ('http_error', 'reconciled', 0))
        self.session.post = original
        provider.dispatch('run', 'review', 'next-key', self.model, self.body, 'https://fixture.invalid', 'fixture-secret')
        self.assertEqual(provider.ledger.rows()[1]['status'], 'received')

    def test_a_request_beyond_the_context_has_its_own_error(self):
        from harness.contracts import ContextLimitError

        class Response:
            status_code = 400
            text = json.dumps({'error': {'message': 'Your input exceeds the context window', 'code': 400,
                                         'metadata': {'provider_error_code': 'context_length_exceeded'}}})

        self.session.post = lambda url, **kwargs: Response()
        provider = Providers(self.store, self.campaign['data'], self.campaign['id'], {}, self.session)
        with self.assertRaises(ContextLimitError):
            provider.dispatch('run', 'review', 'long-key', self.model, self.body, 'https://fixture.invalid', 'fixture-secret')

    def cut(self, failures):
        import requests
        original, calls = self.session.post, []

        def post(url, **kwargs):
            calls.append(kwargs['json'])
            if len(calls) <= failures:
                raise requests.ConnectionError('connection reset')
            return original(url, **kwargs)

        self.session.post = post
        provider = Providers(self.store, self.campaign['data'], self.campaign['id'], {}, self.session)
        provider.reachable = lambda endpoint: True
        return provider, calls, lambda: provider.dispatch('run', 'review', 'cut-key', self.model, self.body,
                                                          'https://fixture.invalid', 'fixture-secret')

    def test_a_lost_connection_is_resent_once_and_its_maximum_is_booked(self):
        provider, calls, send = self.cut(1)
        self.assertEqual(send(), send())  # the second one reuses the receipt
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0], calls[1])
        lost, received = provider.ledger.rows()
        self.assertEqual((lost['status'], lost['cost_status'], lost['cost']), ('transport_error', 'reconciled', lost['reserved']))
        self.assertEqual(received['status'], 'received')

    def test_a_second_lost_connection_still_stops_the_run(self):
        from harness.providers import UncertainCall
        provider, calls, send = self.cut(9)
        for _ in range(2):
            with self.assertRaises(UncertainCall):
                send()
        self.assertEqual(len(calls), 2)

    def test_the_retry_waits_for_the_connection_without_spending_run_time(self):
        provider, calls, send = self.cut(1)
        answers, clock = [False, False, True], [100.0]
        provider.reachable = lambda endpoint: answers.pop(0)
        with patch('harness.providers.time.sleep', side_effect=lambda seconds: clock.__setitem__(0, clock[0] + seconds)), \
                patch('harness.providers.time.monotonic', side_effect=lambda: clock[0]):
            send()
        self.assertEqual((len(calls), answers, provider.moderation_wait), (2, [], 10.0))

    def orphan(self, campaign, key='cut-key', run='run'):
        provider = Providers(self.store, campaign['data'], campaign['id'], {}, self.session)
        from harness.providers import bind_provider_route
        return provider.ledger.begin(campaign['id'], run, 'review', key, bind_provider_route(self.body, self.model),
                                     self.model, campaign['data']['review_budget'],
                                     campaign['data']['campaign_cost_limit'], campaign['data'].get('budget_group'))[0]

    def test_a_call_whose_process_died_does_not_block_a_later_run(self):
        from harness.providers import UncertainCall
        call = self.orphan(self.campaign)
        provider, calls, send = self.cut(0)
        with self.assertRaises(UncertainCall):  # never repeated within its own campaign
            send()
        self.assertEqual(calls, [])
        later = Providers(self.store, {**self.campaign['data'], 'budget_group': None}, 'later-campaign', {}, self.session)
        again = lambda: later.dispatch('run-2', 'review', 'cut-key', self.model, self.body, 'https://fixture.invalid', 'fixture-secret')
        self.assertEqual(again(), again())
        self.assertEqual(len(calls), 1)
        old = next(row for row in later.ledger.rows() if row['id'] == call['id'])
        self.assertEqual((old['status'], old['cost_status'], old['cost']), ('interrupted', 'reconciled', old['reserved']))
        self.assertEqual([r['data']['call_id'] for r in self.store.list('call_abandoned', self.campaign['id'])], [call['id']])

    def test_a_failure_of_another_campaign_does_not_block_a_later_run(self):
        from harness.providers import UncertainCall
        provider, calls, send = self.cut(2)
        with self.assertRaises(UncertainCall):
            send()
        later = Providers(self.store, self.campaign['data'], 'later-campaign', {}, self.session)
        later.ledger.release_abandoned('cut-key', 'later-campaign')
        self.assertFalse([row for row in later.ledger.rows() if row['cost_status'] == 'unknown'])
        with self.store.connect() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM calls WHERE logical_key='cut-key'").fetchone())

    def test_the_next_page_of_an_evaluation_settles_what_a_stopped_process_left(self):
        # The pages of an evaluation share one campaign: one cut call left all the others without a verdict.
        from harness.providers import LIVE_CALLS, UncertainCall
        cut = self.orphan(self.campaign)
        provider, calls, _send = self.cut(0)
        other = lambda: provider.dispatch('page-2', 'review', 'page-2-key', self.model, self.body, 'https://fixture.invalid', 'fixture-secret')
        with self.assertRaises(UncertainCall):
            other()
        LIVE_CALLS.add(cut['id'])
        try:
            self.assertEqual(provider.ledger.settle_unanswered(self.campaign['id']), [], 'somebody waits for it')
        finally:
            LIVE_CALLS.discard(cut['id'])
        self.assertEqual(len(provider.ledger.settle_unanswered(self.campaign['id'])), 1)
        other()
        self.assertEqual(len(calls), 1)
        old = next(row for row in provider.ledger.rows() if row['id'] == cut['id'])
        self.assertEqual((old['status'], old['cost_status'], old['cost']), ('interrupted', 'reconciled', old['reserved']))
        self.assertEqual(provider.ledger.settle_unanswered(self.campaign['id']), [])

    def test_an_answered_call_keeps_its_key(self):
        provider, calls, send = self.cut(0)
        send()
        self.assertEqual(provider.ledger.release_abandoned('cut-key', 'later-campaign'), [])
        send()
        self.assertEqual(len(calls), 1)


if __name__ == '__main__':
    unittest.main()
