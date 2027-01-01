import unittest
from unittest.mock import patch

from harness.contracts import ContractError
from harness.environment import CONNECTION_WAIT_SECONDS, Environment

OUTAGE = 'Evaluator HTTP 422: Error: getaddrinfo ENOTFOUND www.example.test'


class Records:
    def __init__(self):
        self.kinds = []

    def append(self, kind, data, campaign):
        self.kinds.append(kind)


class ConnectionWaitTest(unittest.TestCase):
    """A short outage stopped runs whose page was already captured."""

    def send(self, replies):
        environment = Environment.__new__(Environment)
        environment.store, self.waited, clock = Records(), [], [0.0]
        environment.wait_sink = self.waited.append

        def post(path, body):
            reply = replies.pop(0) if len(replies) > 1 else replies[0]
            if isinstance(reply, str):
                raise ContractError(reply)
            return reply

        environment.post = post
        with patch('harness.environment.time.sleep', side_effect=lambda s: clock.__setitem__(0, clock[0] + s)), \
                patch('harness.environment.time.monotonic', side_effect=lambda: clock[0]):
            return environment._post_when_connected('/x', {}, 'campaign', 'audit')

    def test_the_request_is_repeated_when_the_connection_returns(self):
        self.assertEqual(self.send([OUTAGE, OUTAGE, {'ok': True}]), {'ok': True})
        self.assertEqual(sum(self.waited), 30)

    def test_a_long_outage_still_fails(self):
        with self.assertRaises(ContractError):
            self.send([OUTAGE])
        self.assertEqual(sum(self.waited), CONNECTION_WAIT_SECONDS)

    def test_other_errors_are_not_repeated(self):
        with self.assertRaises(ContractError):
            self.send(['Evaluator HTTP 422: Target crashed'])
        self.assertEqual(self.waited, [])


if __name__ == '__main__':
    unittest.main()
