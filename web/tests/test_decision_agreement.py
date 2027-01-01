import tempfile
import unittest

from harness import decision_agreement as da


def window(index, decision, **choices):
    return {'index': index, 'decision': decision, 'choices': choices}


class DecisionAgreementTests(unittest.TestCase):
    def test_kappa_matches_the_textbook_value(self):
        a = ['yes', 'yes', 'no', 'no', 'yes']
        b = ['yes', 'no', 'no', 'no', 'yes']
        self.assertAlmostEqual(da.cohen_kappa(a, b), 0.32 / 0.52)
        self.assertEqual(da.cohen_kappa(a, a), 1.0)

    def test_kappa_is_undefined_when_both_raters_use_one_label(self):
        self.assertIsNone(da.cohen_kappa(['meets'] * 4, ['meets'] * 4))
        self.assertEqual(da.summary(['meets'] * 4, ['meets'] * 4)['agreement'], 1.0)

    def test_confusion_matrix_counts_every_pair(self):
        matrix = da.confusion(['meets', 'meets', 'material_defect'], ['meets', 'material_defect', 'material_defect'])
        self.assertEqual(matrix, {'material_defect': {'material_defect': 1, 'meets': 0},
                                  'meets': {'material_defect': 1, 'meets': 1}})

    def test_report_pairs_windows_and_dimensions_by_index(self):
        a = {'status': 'rejected', 'windows': [window(1, 'admitted', controls='meets', presentation='meets'),
                                               window(2, 'rejected', controls='material_defect', presentation='meets')]}
        b = {'status': 'admitted', 'windows': [window(2, 'admitted', controls='meets', presentation='meets'),
                                               window(1, 'admitted', controls='meets', presentation='meets')]}
        result = da.report([{'a': a, 'b': b}])
        self.assertEqual(result['pages']['n'], 1)
        self.assertEqual(result['windows']['n'], 2)
        self.assertEqual(result['windows']['agreement'], 0.5)
        self.assertEqual(result['dimensions']['n'], 4)
        self.assertEqual(result['by_dimension']['controls']['confusion']['material_defect']['meets'], 1)
        self.assertEqual(result['by_dimension']['presentation']['agreement'], 1.0)

    def test_study_campaign_is_separate_and_capped(self):
        manifest = {'study_id': 's', 'review_budget': {'max_cost_usd': 5, 'max_seconds': 60, 'max_calls': 4, 'max_output_tokens': 10},
                    'repair_budget': {'max_cost_usd': 5}, 'campaign_cost_limit': 30, 'budget_group': 'g', 'decision_model': {'id': 'a'}}
        from harness.store import Store
        with tempfile.TemporaryDirectory() as root:
            providers = da.study_providers(Store(root), {}, manifest, {'id': 'b'}, 0.25)
        self.assertTrue(providers.campaign.startswith('decision-agreement-'))
        self.assertEqual(providers.manifest['campaign_cost_limit'], 0.25)
        self.assertEqual(providers.manifest['review_budget']['max_cost_usd'], 0.25)
        self.assertEqual(providers.manifest['repair_budget']['max_cost_usd'], 0)
        self.assertIsNone(providers.manifest['budget_group'])
        self.assertEqual(providers.manifest['decision_model'], {'id': 'b'})
        self.assertEqual(manifest['campaign_cost_limit'], 30)  # the original manifest is not modified


if __name__ == '__main__':
    unittest.main()
