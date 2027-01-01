"""A patch of a regenerated incumbent is verified as a regenerated page (sohu, block 2)."""
import inspect
import unittest

import test_slider_bridge
import harness.remediation_bridge as bridge_module


class RegeneratedLineageTests(test_slider_bridge.BridgeTests):
    def lineage(self, level, incumbent_lineage):
        self.manifest['conditions'] = [{'id': 'P', 'level': level, 'worker_id': 'cheap'}]
        bridge = self.bridge()
        bridge.state['incumbent']['regenerated_lineage'] = incumbent_lineage
        bridge.begin_iteration(1)
        return bridge.regenerated_lineage

    def test_patch_of_original_is_patched(self):
        self.assertFalse(self.lineage(1, False))

    def test_patch_of_regenerated_incumbent_keeps_regenerated_lineage(self):
        self.assertTrue(self.lineage(1, True))

    def test_verifier_category_and_retained_incumbent_use_the_lineage(self):
        source = inspect.getsource(bridge_module.Bridge)
        self.assertIn("category='generated' if getattr(self,'regenerated_lineage',self.level>=4) else 'patched'", source)
        self.assertIn("'regenerated_lineage':getattr(self,'regenerated_lineage',self.level>=4)", source)
        # Regeneration (P3/P4, wire level 4+) always starts a regenerated lineage.
        self.assertIn("self.regenerated_lineage=self.level>=4 or bool(parent.get('regenerated_lineage'))", source)


# Run only the tests defined here, not the inherited bridge tests.
for name in [n for n in dir(test_slider_bridge.BridgeTests) if n.startswith('test_')]:
    if name not in RegeneratedLineageTests.__dict__:
        setattr(RegeneratedLineageTests, name, None)

if __name__ == '__main__':
    unittest.main()
