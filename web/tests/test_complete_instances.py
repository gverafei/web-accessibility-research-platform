import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))

from evidence_patterns import MAX_SINGLE, examples, signature, summarize
from harness.html_tools import axe_failure_evidence
from ibm_metrics import failure_evidence


def node(name, text='', color=None):
    return {'target': [f'#{text or name}'], 'html': f'<a class="{name}">{text}</a>',
            'failureSummary': f'Fix:\n  contrast of {name}', 'computed_style': {'color': color}}


TARGET, HTML = (lambda n: n['target']), (lambda n: n['html'])


class CompleteInstancesTest(unittest.TestCase):
    """The model saw the first four nodes and repaired four per candidate."""

    def test_examples_show_different_patterns(self):
        nodes = [node('menu', f'm{i}') for i in range(10)] + [node('card', f'c{i}') for i in range(5)] + [node('foot')]
        self.assertEqual([TARGET(n)[0] for n in examples(nodes, TARGET, HTML)], ['#m0', '#c0', '#foot', '#m1'])

    def test_every_instance_is_represented(self):
        nodes = [node('menu', f'm{i}') for i in range(10)] + [node(f'one{i}') for i in range(9)]
        shown = examples(nodes, TARGET, HTML)
        result = summarize(nodes, TARGET, HTML, lambda n: n['failureSummary'], shown)
        singles = [n for n in shown if 'one' in n['html']]
        self.assertEqual(sum(p['count'] for p in result['repeated_patterns']) + len(singles) + len(result['other_instances']), 19)
        self.assertEqual(result['repeated_patterns'][0]['failure'], 'Fix: contrast of menu')
        self.assertNotIn('instances_not_listed', result)

    def test_what_is_left_out_is_declared(self):
        result = summarize([node(f'one{i}') for i in range(MAX_SINGLE + 7)], TARGET, HTML)
        self.assertEqual((len(result['other_instances']), result['instances_not_listed']), (MAX_SINGLE, 7))

    def test_axe_and_ibm_evidence_list_the_other_instances(self):
        with tempfile.TemporaryDirectory() as folder:
            axe, ibm = Path(folder) / 'axe.json', Path(folder) / 'ibm.json'
            axe.write_text(json.dumps({'violations': [{'id': 'color-contrast', 'tags': ['wcag2aa'],
                                                       'nodes': [node(f'one{i}') for i in range(6)]}]}))
            ibm.write_text(json.dumps([{'ruleId': 'r', 'value': ['VIOLATION', 'FAIL'], 'message': f'm{i}',
                                        'snippet': f'<p class="p{i}">', 'path': {'dom': f'/html[1]/body[1]/p[{i + 1}]'}}
                                       for i in range(6)]))
            for rule in (axe_failure_evidence(axe)[0], failure_evidence(ibm)[0]):
                self.assertEqual((len(rule['nodes']), len(rule['other_instances'])), (4, 2))
                self.assertTrue(rule['other_instances'][0]['failure'])

    def test_a_shortened_attribute_is_not_part_of_the_pattern(self):
        nodes = [{'target': [f'.dots > div:nth-child({i})'], 'html': '<div role="button" class="slider-0...">'} for i in range(5)]
        self.assertEqual(summarize(nodes, TARGET, HTML)['repeated_patterns'][0]['pattern'], 'div[role="button"]')
        nodes = [{'target': [f'.dots > a:nth-child({i})'], 'html': '<a class="slider-0...">'} for i in range(5)]
        self.assertEqual(summarize(nodes, TARGET, HTML)['repeated_patterns'][0]['pattern'], '.dots > a')
        self.assertEqual(signature('<svg width="10">'), 'svg')


if __name__ == '__main__':
    unittest.main()
