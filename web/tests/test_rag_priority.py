import unittest

from harness.retrieval import measured_concepts


class RagPriorityTest(unittest.TestCase):
    def test_ibm_only_defects_reach_the_retriever(self):
        audit = {'failures': [], 'lighthouse_failures': [],
                 'ibm_failures': [{'rule': 'ibm:svg_graphics_labelled', 'instances_total': 58}]}
        self.assertEqual([d['id'] for d in measured_concepts(audit)], ['svg-img-alt'])

    def test_webaim_types_and_instance_counts_come_first(self):
        audit = {'failures': [{'id': 'target-size', 'nodes': [{}] * 14},
                              {'id': 'color-contrast', 'nodes': [{}] * 4},
                              {'id': 'landmark-one-main', 'nodes': [{}]}],
                 'ibm_failures': [{'rule': 'ibm:svg_graphics_labelled', 'instances_total': 30}]}
        order = [d['id'] for d in measured_concepts(audit)]
        self.assertEqual(order[:2], ['svg-img-alt', 'color-contrast'])
        self.assertLess(order.index('color-contrast'), order.index('target-size'))

    def test_axe_rule_is_not_duplicated_by_its_ibm_equivalent(self):
        audit = {'failures': [{'id': 'color-contrast', 'nodes': [{}]}],
                 'ibm_failures': [{'rule': 'ibm:text_contrast_sufficient', 'instances_total': 9}]}
        self.assertEqual([d['id'] for d in measured_concepts(audit)], ['color-contrast'])


if __name__ == '__main__':
    unittest.main()
