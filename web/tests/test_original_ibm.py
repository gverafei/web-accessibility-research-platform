"""An original without its IBM count leaves every candidate uncompared on IBM (purplant.es)."""
import unittest
from types import SimpleNamespace

from harness.contracts import ContractError
from harness.environment import Environment

CAPTURE = {'data': {'replay_source_id': 'original'}}
SKIPPED = {'results': [{'status': 'completed', 'ibm': {'error': 'IBM Equal Access skipped: no instrument time remaining'}}]}
MEASURED = {'results': [{'status': 'completed', 'ibm': {'violations': 376}}]}


class OriginalIbmTest(unittest.TestCase):
    def environment(self, reply):
        environment = Environment.__new__(Environment)
        self.retries = []
        environment.store = SimpleNamespace(read_blob=lambda ident: b'<p>original</p>',
                                            append=lambda kind, data, campaign: self.retries.append(data))

        def post(*arguments):
            if isinstance(reply, Exception):
                raise reply
            return reply
        environment.post_snapshot = post
        return environment

    def test_only_an_original_without_ibm_is_repeated(self):
        environment = self.environment(MEASURED)
        self.assertTrue(environment._original_without_ibm(SKIPPED, CAPTURE, '<p>original</p>'))
        self.assertFalse(environment._original_without_ibm(SKIPPED, CAPTURE, '<p>candidate</p>'))
        self.assertFalse(environment._original_without_ibm(MEASURED, CAPTURE, '<p>original</p>'))

    def test_the_repeated_measurement_replaces_the_first_only_when_it_has_ibm(self):
        for reply, expected in ((MEASURED, MEASURED), (SKIPPED, SKIPPED), (ContractError('timeout'), SKIPPED)):
            with self.subTest(reply=reply):
                self.assertEqual(self.environment(reply)._repeat_for_ibm(SKIPPED, {}, 'c', 'a', 's'), expected)
                self.assertEqual(len(self.retries), 1)


if __name__ == '__main__':
    unittest.main()
