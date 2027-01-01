"""IBM Equal Access counts are stored as a comparator and never invented."""
import unittest
from unittest.mock import MagicMock

import ibm_metrics


class IbmMetricsTests(unittest.TestCase):
    def test_values_keep_counts_and_reject_invalid_numbers(self):
        row = ibm_metrics.values({'violations': 12, 'failed_rules': 4, 'needs_review': 30, 'recommendations': 7,
                                  'ruleset': 'WCAG_2_2', 'engine_version': '4.0.36', 'raw_path': '/r/x_ibm.json'})
        self.assertEqual(row['ibm_violations'], 12)
        self.assertEqual(row['ibm_ruleset'], 'WCAG_2_2')
        self.assertIsNone(row['ibm_error'])
        bad = ibm_metrics.values({'violations': -1, 'failed_rules': True, 'needs_review': '3'})
        self.assertIsNone(bad['ibm_violations'])
        self.assertIsNone(bad['ibm_failed_rules'])
        self.assertIsNone(bad['ibm_needs_review'])

    def test_missing_or_failed_measurement_is_null_with_reason(self):
        self.assertIsNone(ibm_metrics.values(None)['ibm_violations'])
        failed = ibm_metrics.values({'error': 'IBM Equal Access timeout after 90000 ms', 'ruleset': 'WCAG_2_1'})
        self.assertIsNone(failed['ibm_violations'])
        self.assertIn('timeout', failed['ibm_error'])

    def test_persist_updates_only_supported_tables(self):
        cursor = MagicMock()
        ibm_metrics.persist(cursor, 'remediation_iterations', 9, {'violations': 3})
        sql, params = cursor.execute.call_args[0]
        self.assertIn('UPDATE remediation_iterations SET ibm_violations=%s', sql)
        self.assertEqual(params[0], 3)
        self.assertEqual(params[-1], 9)
        with self.assertRaises(ValueError):
            ibm_metrics.persist(cursor, 'experiments', 1, {})

    def test_reduction(self):
        self.assertEqual(ibm_metrics.reduction(40, 10), 75.0)
        self.assertEqual(ibm_metrics.reduction(10, 15), -50.0)
        self.assertIsNone(ibm_metrics.reduction(0, 0))
        self.assertIsNone(ibm_metrics.reduction(None, 3))



class RepairFailuresTests(unittest.TestCase):
    """A reworked page is told the IBM findings that keep it from being admitted."""
    AUDIT = {'patch_failures': [{'rule': 'color-contrast'}],
             'ibm_failures': [{'rule': 'ibm:aria_article_label_unique', 'instances_total': 16}]}

    def rules(self, audit, targets):
        from ibm_metrics import repair_failures
        return [item['rule'] for item in repair_failures(audit, targets)]

    def test_ibm_joins_axe_when_it_decides_the_run(self):
        both = ['color-contrast', 'ibm:aria_article_label_unique']
        self.assertEqual(self.rules(self.AUDIT, {'max_ibm': 0}), both)
        self.assertEqual(self.rules(self.AUDIT, {'min_ibm_score': 85}), both)

    def test_axe_alone_when_ibm_is_only_a_comparator(self):
        self.assertEqual(self.rules(self.AUDIT, {'max_axe': 0}), ['color-contrast'])

    def test_no_finding_twice_and_the_stored_audit_is_not_changed(self):
        audit = {'patch_failures': list(self.AUDIT['ibm_failures']), 'ibm_failures': self.AUDIT['ibm_failures']}
        self.assertEqual(self.rules(audit, {'max_ibm': 0}), ['ibm:aria_article_label_unique'])
        self.assertEqual(len(self.AUDIT['patch_failures']), 1)

    def test_an_audit_without_ibm(self):
        self.assertEqual(self.rules({'patch_failures': None}, {'max_ibm': 0}), [])


if __name__ == '__main__':
    unittest.main()


class IbmCriterionTests(unittest.TestCase):
    def test_target_is_optional(self):
        self.assertTrue(ibm_metrics.target_met(None, {'max_axe': 5}))
        self.assertTrue(ibm_metrics.target_met(3, {'max_ibm': 5}))
        self.assertFalse(ibm_metrics.target_met(9, {'max_ibm': 5}))
        self.assertFalse(ibm_metrics.target_met(None, {'max_ibm': 5}))
        self.assertEqual(ibm_metrics.gap(9, {'max_ibm': 5}), 0.8)
        self.assertEqual(ibm_metrics.gap(9, {'max_ibm': None}), 0.0)
        self.assertEqual(ibm_metrics.gap(9, {'max_ibm': 5}, normalized=False), 4.0)

    def test_xpath_becomes_an_exact_nth_of_type_selector(self):
        self.assertEqual(ibm_metrics.css_from_xpath('/html[1]/body[1]/div[2]/a[3]'),
                         'html > body > div:nth-of-type(2) > a:nth-of-type(3)')
        self.assertIsNone(ibm_metrics.css_from_xpath('/html[1]/body[1]/svg:svg[1]'))

    def test_evidence_groups_violations_only(self):
        import json, tempfile, os
        items = [{'ruleId': 'label_name_visible', 'value': ['VIOLATION', 'FAIL'], 'wcag': ['2.5.3 A'],
                  'path': {'dom': '/html[1]/body[1]/a[1]'}, 'message': 'Accessible name does not match', 'snippet': '<a>'},
                 {'ruleId': 'label_name_visible', 'value': ['VIOLATION', 'FAIL'], 'wcag': ['2.5.3 A'],
                  'path': {'dom': '/html[1]/body[1]/a[2]'}, 'message': 'Accessible name does not match', 'snippet': '<a>'},
                 {'ruleId': 'skip_main_exists', 'value': ['RECOMMENDATION', 'FAIL'], 'path': {'dom': '/html[1]'}}]
        with tempfile.NamedTemporaryFile('w', suffix='.json', delete=False) as handle:
            json.dump(items, handle)
        self.addCleanup(os.unlink, handle.name)
        evidence = ibm_metrics.failure_evidence(handle.name)
        self.assertEqual(len(evidence), 1)
        self.assertEqual(evidence[0]['rule'], 'ibm:label_name_visible')
        self.assertEqual(evidence[0]['nodes'][1]['target'], ['html > body > a:nth-of-type(2)'])


class IbmCriterionWiringTests(unittest.TestCase):
    def test_progress_targets_include_ibm_only_when_set(self):
        from harness.progress_continuation import targets_met
        audit = {'axe': 2, 'lighthouse': 95, 'ibm': 12}
        self.assertTrue(targets_met(audit, {'max_axe': 3, 'min_lighthouse': 90}))
        self.assertFalse(targets_met(audit, {'max_axe': 3, 'min_lighthouse': 90, 'max_ibm': 10}))
        self.assertTrue(targets_met(audit, {'max_axe': 3, 'min_lighthouse': 90, 'max_ibm': 12}))

    def test_distance_adds_the_ibm_gap(self):
        from harness.controller import distance
        self.assertEqual(distance(3, 90, {'max_axe': 3, 'min_lighthouse': 90}, 40), 0)
        self.assertEqual(distance(3, 90, {'max_axe': 3, 'min_lighthouse': 90, 'max_ibm': 10}, 15), 0.5)


class IbmEvidenceForModelsTests(unittest.TestCase):
    def test_barriers_axe_already_reports_are_sent_once(self):
        import json, tempfile, os
        folder = tempfile.mkdtemp()
        axe = os.path.join(folder, 'axe.json'); ibm = os.path.join(folder, 'ibm.json')
        with open(axe, 'w') as handle:
            json.dump({'violations': [{'id': 'color-contrast', 'tags': ['wcag2aa', 'wcag143'],
                                       'nodes': [{'html': '<a class="nav" href="/x">Mi UV</a>'}]}]}, handle)
        with open(ibm, 'w') as handle:
            json.dump([
                # Same element and criterion as Axe, attributes in another order: dropped.
                {'ruleId': 'text_contrast_sufficient', 'value': ['VIOLATION', 'FAIL'], 'wcag': ['1.4.3 AA'],
                 'snippet': '<a href="/x" class="nav">', 'path': {'dom': '/html[1]/body[1]/a[1]'}, 'message': 'contrast'},
                # Same element, another criterion: kept.
                {'ruleId': 'label_name_visible', 'value': ['VIOLATION', 'FAIL'], 'wcag': ['2.5.3 A'],
                 'snippet': '<a href="/x" class="nav">', 'path': {'dom': '/html[1]/body[1]/a[1]'}, 'message': 'name'},
            ], handle)
        rules = [item['rule'] for item in ibm_metrics.failure_evidence(ibm, 8, axe)]
        self.assertEqual(rules, ['ibm:label_name_visible'])
        self.assertEqual(len(ibm_metrics.failure_evidence(ibm, 8)), 2)

    def test_patch_prompt_names_ibm_evidence_apart_from_axe(self):
        import json
        from remediation_interventions import approach, VERSION
        from remediation_patch_prompt import patch_prompt
        text = patch_prompt(json.dumps({'version': 1}), [{'rule': 'list'}, {'rule': 'ibm:aria_widget_labelled'}],
                            [], '', approach(1, VERSION), 'Preserve', 1, 5)
        start = text.index('{"iteration"')
        state, _end = json.JSONDecoder().raw_decode(text, start)
        self.assertEqual([item['rule'] for item in state['measured_axe_failures']], ['list'])
        self.assertEqual([item['rule'] for item in state['measured_ibm_equal_access_failures']],
                         ['ibm:aria_widget_labelled'])
        without = patch_prompt(json.dumps({'version': 1}), [{'rule': 'list'}], [], '', approach(1, VERSION),
                               'Preserve', 1, 5)
        self.assertNotIn('measured_ibm_equal_access_failures', without)


class IbmStatusCriterionTests(unittest.TestCase):
    def test_status_minimum_decides_and_measures_the_gap(self):
        targets = {'min_ibm_score': 85}
        self.assertTrue(ibm_metrics.target_met(60, targets, 85))
        self.assertFalse(ibm_metrics.target_met(2, targets, 84))
        self.assertFalse(ibm_metrics.target_met(2, targets, None))
        self.assertEqual(ibm_metrics.gap(60, targets, score=80), 0.05)
        self.assertEqual(ibm_metrics.gap(60, targets, normalized=False, score=80), 5.0)
        self.assertEqual(ibm_metrics.gap(60, targets, score=90), 0.0)
        self.assertEqual(ibm_metrics.describe(targets), 'IBM >= 85%')
        # Earlier runs keep their violations maximum.
        self.assertTrue(ibm_metrics.target_met(9, {'max_ibm': 10}))
        self.assertFalse(ibm_metrics.criterion({}))

    def test_progress_uses_the_status_target(self):
        from harness.progress_continuation import targets_met, relation
        audit = {'axe': 2, 'lighthouse': 95, 'ibm': 29, 'ibm_score': 89}
        self.assertTrue(targets_met(audit, {'max_axe': 5, 'min_lighthouse': 90, 'min_ibm_score': 85}))
        self.assertFalse(targets_met(audit, {'max_axe': 5, 'min_lighthouse': 90, 'min_ibm_score': 90}))
        previous = {'axe': 2, 'lighthouse': 95, 'ibm': 29, 'ibm_score': 88}
        self.assertEqual(relation(previous, {**audit, 'ibm_status_target': True, 'ibm_target': True}), 'improved')
