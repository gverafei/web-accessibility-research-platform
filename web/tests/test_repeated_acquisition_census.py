import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from accessibility_taxonomy import inventory


class RepeatedAcquisitionCensusTests(unittest.TestCase):
    """The second attempt of a page writes the same files as the first (interia.pl)."""

    def test_the_repeated_attempt_stores_its_own_census(self):
        with tempfile.TemporaryDirectory() as folder:
            real = Path
            source, axe = real(folder, 'page.html'), real(folder, 'page.axe.json')
            axe.write_text(json.dumps({'violations': [], 'passes': [], 'incomplete': []}))
            item = {'source_snapshot_path': str(source), 'axe': {'raw_path': str(axe)}, 'url': 'https://example.org/'}
            # The evidence folder of the platform is /results; here it is the temporary one.
            with patch('pathlib.Path', lambda value, *rest: real(folder if str(value) == '/results' else value, *rest)):
                source.write_text('<html lang="en"><title>One</title><body><p>First</p></body></html>')
                first = inventory.acquired_inventory(item)
                self.assertEqual(inventory.read_acquired(str(source)), first)
                source.write_text('<html lang="en"><title>Two</title><body><p>Second</p></body></html>')
                with self.assertRaises(ValueError):
                    inventory.acquired_inventory(item)
                inventory.discard_acquired(str(source))
                second = inventory.acquired_inventory(item)
                self.assertNotEqual(first, second)
                inventory.discard_acquired(None)
