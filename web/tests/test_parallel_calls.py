"""Simultaneous calls of one run through the real store, ledger and dispatcher; only HTTP is synthetic."""
import json
import tempfile
import threading
import time
import unittest

import requests

from harness.parallel_calls import ordered
from harness.providers import LIVE_CALLS, BudgetStop, Providers, UncertainCall
from harness.store import Store

MODEL = {'model': 'synthetic/judge', 'provider': 'openrouter', 'context_length': 100000, 'pricing_source': 'synthetic',
         'input_usd_per_million': 1, 'output_usd_per_million': 1}


class Response:
    status_code, headers, encoding = 200, {}, 'utf-8'

    def __init__(self, payload):
        self.text = json.dumps(payload)


class Session:
    """Answers after a short wait and records how many requests were open at once."""
    def __init__(self, act=None):
        self.lock, self.open, self.peak, self.sent, self.act = threading.Lock(), 0, 0, [], act

    def post(self, endpoint, json=None, **_):
        with self.lock:
            self.open += 1
            self.peak = max(self.peak, self.open)
            self.sent.append(json['messages'][0]['content'])
            order = len(self.sent)
        try:
            time.sleep(.05)
            if self.act:
                self.act(order, json)
            return Response({'model': MODEL['model'], 'usage': {'prompt_tokens': 10, 'completion_tokens': 5, 'cost': .001},
                             'choices': [{'message': {'content': json['messages'][0]['content']}, 'finish_reason': 'stop'}]})
        finally:
            with self.lock:
                self.open -= 1


class ParallelCallTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.store = Store(temporary.name)

    def providers(self, session, **budget):
        review = {'max_cost_usd': 5, 'max_seconds': 600, 'max_calls': 50, 'max_output_tokens': 100, **budget}
        group = {'id': 'g', 'stage': 'remediation', 'total_usd': 5, 'stage_limits': {'remediation': 5}}
        manifest = {'review_budget': review, 'repair_budget': review, 'campaign_cost_limit': 5, 'budget_group': group}
        self.store.append('campaign', manifest, ident='c')
        providers = Providers(self.store, manifest, 'c', {}, session)
        providers.connection_wait_seconds = 0
        return providers

    def ask(self, providers, name):
        body = {'model': MODEL['model'], 'messages': [{'role': 'user', 'content': name}], 'max_tokens': 100}
        return providers.dispatch('run', 'review', name, MODEL, body, 'https://provider.example/', 'credential')

    def test_calls_of_one_run_overlap_and_every_charge_is_recorded(self):
        session = Session()
        providers = self.providers(session)
        names = ['q' + str(i) for i in range(12)]
        answers = list(ordered(lambda name: self.ask(providers, name), names))
        self.assertEqual([a['choices'][0]['message']['content'] for a in answers], names)
        self.assertGreater(session.peak, 1)
        rows = providers.ledger.rows('c')
        self.assertEqual(({r['status'] for r in rows}, {r['cost_status'] for r in rows}), ({'received'}, {'provider_reported'}))
        self.assertAlmostEqual(sum(r['cost'] for r in rows), .012)
        self.assertEqual(LIVE_CALLS, set())
        self.assertEqual(len(providers.ledger.keyed('q1')), 3, 'q1, q10 and q11')

    def test_a_call_left_by_a_stopped_process_still_blocks_the_campaign(self):
        providers = self.providers(Session())
        self.ask(providers, 'first')
        with self.store.connect() as db:
            db.execute("UPDATE calls SET status='dispatching'")
        with self.assertRaises(UncertainCall):
            self.ask(providers, 'second')

    def test_an_unknown_charge_blocks_later_calls_but_not_those_in_progress(self):
        def act(order, body):
            if body['messages'][0]['content'] == 'q0':
                raise requests.ConnectionError('synthetic')
        session = Session(act)
        providers = self.providers(session)
        providers.retry_lost_connection = False
        with self.assertRaises(UncertainCall):
            list(ordered(lambda name: self.ask(providers, name), ['q' + str(i) for i in range(20)], workers=3))
        self.assertLess(len(session.sent), 8)
        statuses = {r['logical_key']: r['status'] for r in providers.ledger.rows('c')}
        self.assertEqual(statuses.pop('q0'), 'transport_error')
        self.assertEqual(set(statuses.values()), {'received'})
        with self.assertRaises(UncertainCall):
            self.ask(providers, 'later')

    def test_a_lost_connection_is_retried_while_other_calls_continue(self):
        lost = []

        def act(order, body):
            if body['messages'][0]['content'] == 'q1' and not lost:
                lost.append(order)
                raise requests.ConnectionError('synthetic')
        providers = self.providers(Session(act))
        self.assertEqual(len(list(ordered(lambda name: self.ask(providers, name), ['q' + str(i) for i in range(8)]))), 8)
        self.assertEqual(len(providers.ledger.rows('c')), 9)

    def test_reservations_in_progress_wait_instead_of_stopping_the_run(self):
        # One reservation is about US$0.0013; the charge is 0.001: two do not fit at once, three charges do.
        providers = self.providers(Session(), max_cost_usd=.0035)
        self.assertEqual(len(list(ordered(lambda name: self.ask(providers, name), ['a', 'b', 'c']))), 3)
        with self.assertRaises(BudgetStop):
            self.ask(providers, 'd')

    def test_simultaneous_waits_are_excluded_once_and_reach_the_time_limit(self):
        providers = self.providers(Session(), max_seconds=.3)
        providers.repair_deadline = time.time() + 100
        started = time.monotonic()
        self.ask(providers, 'first')
        time.sleep(.3)
        with self.assertRaises(BudgetStop):
            self.ask(providers, 'late')
        waited = time.monotonic() - started
        providers.exclude(waited / 2)
        providers.exclude(waited)
        providers.exclude(waited / 3)
        self.assertAlmostEqual(providers.moderation_wait, waited, delta=.02)
        self.ask(providers, 'after the excluded wait')

    def test_repeated_evidence_is_judged_once_by_simultaneous_batches(self):
        from accessibility_taxonomy.judgment_cache import ASKING, judge, save
        campaign = self.providers(Session())
        asked, parts, lock = [], [], threading.Lock()

        def batch(number):
            keys = {f'{number}-{i}': 'evidence-' + str(i if i < 3 else number * 10 + i) for i in range(5)}
            keys[f'{number}-again'] = keys[f'{number}-4']

            def ask(names, part):
                with lock:
                    asked.extend(keys[name] for name in names)
                    parts.append(part)
                time.sleep(.05)
                if number == 0 and len(parts) == 1:
                    raise ValueError('synthetic')
                return {name: {'type': 'choice', 'choice': keys[name]} for name in names}
            try:
                return keys, judge(self.store, keys, ask, lambda k, a: save(self.store, campaign, k, a, 'parent')), parts
            except ValueError:
                return None
        results = [r for r in ordered(batch, range(5))]
        for keys, (answers, references), _ in filter(None, results):
            self.assertEqual({name: a['choice'] for name, a in answers.items()}, keys)
            self.assertEqual(set(references), set(keys))
        succeeded = asked[5:] if None in results else asked
        self.assertEqual(len(succeeded), len(set(succeeded)))
        self.assertEqual(ASKING, set())

    def test_items_after_a_failure_do_not_start(self):
        started = []

        def work(item):
            started.append(item)
            time.sleep(.02)
            if item == 1:
                raise ValueError('synthetic')
            return item
        found = []
        with self.assertRaisesRegex(ValueError, 'synthetic'):
            for value in ordered(work, range(30), workers=3):
                found.append(value)
        self.assertEqual(found, [0])
        self.assertLess(len(started), 9)


if __name__ == '__main__':
    unittest.main()
