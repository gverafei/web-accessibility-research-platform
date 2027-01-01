import tempfile
import unittest

from harness.store import Store
from harness.contracts import ContractError
from accessibility_taxonomy.supplement import resolve


class SupplementVersionTests(unittest.TestCase):
    """The Python side must accept every supplement version the evaluator emits."""

    def base(self, store):
        return store.append('taxonomy_assessment', {'document_sha256': 'doc', 'measurement_cost_usd': 0, 'opportunities': []})

    def test_current_evaluator_version_is_accepted(self):
        import pathlib, re
        source = pathlib.Path('/evaluator/taxonomy_supplement.js')  # mounted by scripts/run_tests.sh
        if not source.exists():
            source = pathlib.Path(__file__).resolve().parents[2] / 'evaluator' / 'taxonomy_supplement.js'
        version = re.search(r"VERSION='([^']+)'", source.read_text()).group(1)
        with tempfile.TemporaryDirectory() as root:
            store = Store(root)
            base = self.base(store)
            self.assertEqual(resolve(store, None, 'run', base, {'version': version, 'document_sha256': 'doc', 'items': []}, {}), base)

    def test_unknown_version_is_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            store = Store(root)
            with self.assertRaises(ContractError):
                resolve(store, None, 'run', self.base(store), {'version': 'rendered-taxonomy-supplement-v99', 'document_sha256': 'doc'}, {})


if __name__ == '__main__':
    unittest.main()
