"""The A11yResearch evaluation report renders its group analyses for URL lists,
Tranco samples and combined evaluations, with no database or model calls."""
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))
from main import app
import evaluation_report
from routes import experiments
from settings import SETTING_DEFAULTS
from tranco_sampling import TRANCO_STRATA, sample_tranco


def result(index, url, status='completed', **extra):
    row = dict(id=index, experiment_id=1, url=url, normalized_url=url, status=status,
               axe_violations=index * 3, axe_wcag_violations=index * 2,
               axe_wcag_critical=index % 2, axe_wcag_serious=index, axe_wcag_moderate=1,
               axe_wcag_minor=0, axe_wcag_failed_rules=2, axe_wcag_needs_review=3,
               axe_best_practice_issues=1, lighthouse_score=100 - index * 4,
               dom_nodes=300 + index * 150, images=index, links=10 + index,
               execution_seconds=5 + index, created_at='2026-12-16', evaluated_at='2026-12-16',
               screenshot_path=None, source_snapshot_path=None, response_source_path=None,
               axe_raw_path=None, lighthouse_raw_path=None, semantic_findings=None,
               acquisition_signals=None, site_category='Technology',
               site_category_source='harness review: test', error_message=None)
    if status == 'failed':
        row.update({key: None for key in ('axe_violations', 'axe_wcag_violations', 'lighthouse_score')})
        row['error_message'] = 'timeout'
    row.update(extra)
    return row


class FakeCursor:
    """Answers the report queries by their SQL, as MySQL would."""

    def __init__(self, experiment, results, sample=None, runs=()):
        self.experiment, self.results, self.sample, self.runs = experiment, results, sample, list(runs)
        self.last = ''
        self.statements = []

    def execute(self, sql, params=()):
        self.last = ' '.join(sql.split())
        self.statements.append(self.last)

    def fetchone(self):
        if self.last.startswith('SELECT * FROM experiments'):
            return dict(self.experiment)
        if 'FROM tranco_samples' in self.last:
            return dict(self.sample) if self.sample else None
        if 'COUNT(*)' in self.last:
            return {'total': 1}
        if 'experiment_environment' in self.last:
            return {'id': 1, 'experiment_id': 1, 'python_version': '3.13', 'execution_seconds': 60}
        return None

    def fetchall(self):
        if self.last.startswith('SELECT ee.* FROM experiment_environment ee'):
            return []
        if 'FROM remediation_runs' in self.last:
            return [dict(run) for run in self.runs]
        if 'FROM experiment_results' in self.last:
            return [dict(row) for row in self.results]
        return []

    def close(self):
        pass


class EvaluationReportTests(unittest.TestCase):
    def render(self, experiment, results, sample=None, runs=()):
        cursor = FakeCursor(experiment, results, sample, runs)
        conn = MagicMock()
        conn.cursor.return_value = cursor
        settings = dict(SETTING_DEFAULTS)
        with tempfile.TemporaryDirectory() as root, \
                patch.object(experiments, 'get_connection', return_value=conn), \
                patch.object(evaluation_report, 'get_settings', return_value=settings), \
                patch.dict(app.config, {'HARNESS_ROOT': root}):
            response = app.test_client().get('/experiments/1')
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True)[-2000:])
        self.assertTrue(all(sql.startswith('SELECT') for sql in cursor.statements))
        conn.commit.assert_not_called()
        return response.get_data(as_text=True)

    def experiment(self, **extra):
        return {'id': 1, 'title': 'Report fixture', 'status': 'completed', 'source_type': 'urls',
                'experiment_origin': 'evaluation', 'urls': '\n'.join(f'https://site{i}.test/' for i in range(1, 7)),
                'axe_standard': 'wcag22aa', 'axe_include_best_practices': False, 'viewport': '1920x1080',
                'include_semantic': False, 'created_at': '2026-12-16', 'started_at': '2026-12-16',
                'completed_at': '2026-12-16', 'execution_seconds': 60, 'reuse_results': False,
                'source_experiment_id': None, **extra}

    @staticmethod
    def headings(html):
        return [re.sub(r'<[^>]+>', '', h).strip() for h in re.findall(r'<h2[^>]*>(.*?)</h2>', html, re.S)]

    def test_url_list_report_has_group_analyses_and_harness_evidence(self):
        results = [result(i, f'https://site{i}.test/') for i in range(1, 6)]
        results.append(result(6, 'https://site6.test/', status='failed'))
        runs = [{'id': 9, 'source_result_id': 2, 'status': 'accepted', 'total_cost_usd': 0.05, 'execution_seconds': 400}]
        html = self.render(self.experiment(), results, runs=runs)
        headings = self.headings(html)
        for section in ('Study overview', 'URL measurement matrix', 'Cross-tool convergence',
                        'Evidence patterns', 'URL-level evidence'):
            self.assertIn(section, headings)
        self.assertNotIn('Methods and reproducibility', headings)
        self.assertNotIn('Network idle', html)
        self.assertIn('Lighthouse and page measurements', html)
        self.assertIn('Acquisition method', html)
        self.assertIn('Visual verification', html)
        self.assertIn('Interface verification cost (USD)', html)
        self.assertNotIn('LLM cost (USD)', html)
        self.assertIn('Total time', html)
        self.assertNotIn('Tranco measurements by popularity group', html)
        self.assertNotIn('WAVE:', html)
        self.assertEqual(html.count('class="result-panel"'), 6)
        self.assertIn('/remediation/9', html)
        self.assertIn('id="measurementTable"', html)
        self.assertIn('Incomplete dataset', html)

    def test_tranco_report_has_stratified_analysis_and_webaim_comparison(self):
        ranking = [(rank, f'domain{rank}.test') for rank in range(1, 1_000_001, 997)]
        candidates, strata = sample_tranco(ranking, 'ABCD1', 'seed', 2, 1)
        selected = [c for c in candidates if c['role'] == 'selected']
        results = [result(i, c['url']) for i, c in enumerate(selected, 1)]
        sample = {'id': 1, 'experiment_id': 1, 'list_id': 'ABCD1', 'list_sha256': 'a' * 64,
                  'sampling_seed': 'seed', 'strata': json.dumps(strata), 'candidates': json.dumps(candidates),
                  'created_at': '2026-12-16'}
        experiment = self.experiment(source_type='tranco', urls='\n'.join(c['url'] for c in selected))
        html = self.render(experiment, results, sample)
        self.assertIn('Tranco sampling provenance', html)
        self.assertIn('Tranco acquisition by popularity group', html)
        self.assertIn('Tranco measurements by popularity group', html)
        self.assertIn('Comparison with the WebAIM Million 2026', html)
        self.assertIn('URL measurement matrix', self.headings(html))
        for _label, name, _lower, _upper in TRANCO_STRATA:
            self.assertIn(name, html)

    def test_tranco_manifest_lists_every_candidate(self):
        ranking = [(rank, f'domain{rank}.test') for rank in range(1, 1_000_001, 997)]
        candidates, _strata = sample_tranco(ranking, 'ABCD1', 'seed', 1, 1)
        cursor = FakeCursor(None, [], {'list_id': 'ABCD1', 'list_sha256': 'b' * 64, 'sampling_seed': 'seed',
                                       'candidates': json.dumps(candidates)})
        cursor.last = 'FROM tranco_samples'
        cursor.execute = lambda sql, params=(): None
        conn = MagicMock(); conn.cursor.return_value = cursor
        with patch.object(experiments, 'get_connection', return_value=conn):
            response = app.test_client().get('/experiments/1/tranco-sample.csv')
        self.assertEqual(response.status_code, 200)
        lines = response.get_data(as_text=True).strip().splitlines()
        self.assertTrue(lines[0].startswith('list_id,list_sha256,sampling_seed,rank'))
        self.assertEqual(len(lines), len(candidates) + 1)

    def test_combined_report_marks_heterogeneous_provenance(self):
        results = [result(i, f'https://site{i}.test/') for i in range(1, 5)]
        html = self.render(self.experiment(experiment_origin='composed'), results)
        self.assertIn('Heterogeneous provenance', html)
        self.assertIn('Cross-tool convergence', self.headings(html))

    def test_missing_evaluation_returns_not_found(self):
        cursor = FakeCursor(None, [])
        cursor.fetchone = lambda: None
        conn = MagicMock(); conn.cursor.return_value = cursor
        with patch.object(experiments, 'get_connection', return_value=conn):
            response = app.test_client().get('/experiments/404')
        self.assertEqual(response.status_code, 404)


if __name__ == '__main__':
    unittest.main()
