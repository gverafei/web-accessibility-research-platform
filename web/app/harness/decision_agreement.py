"""Paired comparison of two decision models on the same frozen evidence.

A run's interface verifications (recorded capture, audit and
category) are asked again with a second decision model; nothing is captured or
measured again. Window-level choices per dimension and page-level decisions are
paired and summarised with Cohen's kappa and a confusion matrix.

The second model's calls go to a separate study campaign with its own cost cap,
so the original campaign's budget, deadlines and ledger are untouched.

Usage (worker container, calls a paid model):
    python -m harness.decision_agreement --run 3 --model <decision model id> [--max-cost 0.50]
"""
import argparse
import json
import sqlite3
from collections import Counter
from pathlib import Path

from .contracts import ContractError, digest

VERSION = 'decision-model-agreement-v1'
DIMENSIONS_FIELD = 'choices'


def cohen_kappa(first, second):
    """Cohen's kappa for nominal labels; None when chance agreement is total."""
    if len(first) != len(second) or not first:
        raise ValueError('Kappa needs two equally long, non-empty label lists')
    total = len(first)
    observed = sum(a == b for a, b in zip(first, second)) / total
    left, right = Counter(first), Counter(second)
    expected = sum(left[label] * right[label] for label in set(left) | set(right)) / total ** 2
    if expected == 1:
        return None
    return (observed - expected) / (1 - expected)


def confusion(first, second):
    """{label_a: {label_b: count}} over the union of labels, in sorted order."""
    labels = sorted(set(first) | set(second))
    matrix = {a: {b: 0 for b in labels} for a in labels}
    for a, b in zip(first, second):
        matrix[a][b] += 1
    return matrix


def summary(first, second):
    return {'n': len(first), 'agreement': round(sum(a == b for a, b in zip(first, second)) / len(first), 4) if first else None,
            'kappa': (None if not first else (lambda k: None if k is None else round(k, 4))(cohen_kappa(first, second))),
            'confusion': confusion(first, second)}


def pair(first, second):
    """Pair two verification method payloads by window index and dimension."""
    windows_b = {w['index']: w for w in second.get('windows', [])}
    dimension_pairs, window_pairs = [], []
    for window in first.get('windows', []):
        other = windows_b.get(window['index'])
        if other is None:
            continue
        window_pairs.append((window['decision'], other['decision']))
        for name, value in (window.get(DIMENSIONS_FIELD) or {}).items():
            if name in (other.get(DIMENSIONS_FIELD) or {}):
                dimension_pairs.append((name, value, other[DIMENSIONS_FIELD][name]))
    return dimension_pairs, window_pairs


def report(comparisons):
    """Aggregate paired verifications into page, window and per-dimension agreement."""
    pages = [(c['a']['status'], c['b']['status']) for c in comparisons]
    dimension_pairs, window_pairs = [], []
    for c in comparisons:
        dims, wins = pair(c['a'], c['b'])
        dimension_pairs += dims
        window_pairs += wins
    by_dimension = {}
    for name in sorted({name for name, _, _ in dimension_pairs}):
        rows = [(a, b) for n, a, b in dimension_pairs if n == name]
        by_dimension[name] = summary([a for a, _ in rows], [b for _, b in rows])
    return {'version': VERSION,
            'pages': summary([a for a, _ in pages], [b for _, b in pages]),
            'windows': summary([a for a, _ in window_pairs], [b for _, b in window_pairs]),
            'dimensions': summary([a for _, a, _ in dimension_pairs], [b for _, _, b in dimension_pairs]),
            'by_dimension': by_dimension}


def run_verifications(store, run_id):
    """Interface verification records of a SQL run: candidates and the source it verified."""
    db = sqlite3.connect('file:%s?mode=ro' % (Path(store.root) / 'catalogue.sqlite3'), uri=True)
    try:
        rows = db.execute("SELECT id FROM records WHERE kind='evidence_verification' AND id LIKE ? ORDER BY rowid",
                          ('sql-run-%d-%%' % run_id,)).fetchall()
        candidates = [store.get(row[0]) for row in rows]
        captures = {r['data'].get('capture_id') for r in candidates}
        sources = []
        for capture in captures - {None}:
            prefix = capture[:-len('-capture')] if capture.endswith('-capture') else capture
            for (ident,) in db.execute("SELECT id FROM records WHERE kind='evidence_verification' AND id LIKE ? ORDER BY rowid",
                                       (prefix + '%',)).fetchall():
                sources.append(store.get(ident))
    finally:
        db.close()
    return [r for r in sources + candidates
            if (r['data'].get('method') or {}).get('version', '').startswith('interface-verification')]


def study_providers(store, settings, campaign_manifest, model, max_cost):
    """Providers bound to a separate study campaign with its own cap (never the original's)."""
    from .providers import Providers
    review = dict(campaign_manifest['review_budget'], max_cost_usd=max_cost, max_seconds=3600, max_calls=2000)
    manifest = dict(campaign_manifest, decision_model=model, review_budget=review,
                    repair_budget=dict(review, max_cost_usd=0), campaign_cost_limit=max_cost, budget_group=None)
    campaign = 'decision-agreement-' + digest({'version': VERSION, 'source': campaign_manifest.get('study_id'),
                                               'model': model, 'cap': max_cost})[:24]
    return Providers(store, manifest, campaign, settings)


def compare_run(store, settings, run_id, model_b, max_cost=0.5):
    from .decision_models import snapshot
    from .interface_verifier import verify_interface
    records = run_verifications(store, run_id)
    if not records:
        raise ContractError('No interface verifications recorded for this run')
    campaign_manifest = store.get(records[-1]['campaign'])['data']
    model = snapshot(model_b)
    if model['id'] == (records[0]['data'].get('model') or {}).get('id'):
        raise ContractError('Choose a decision model different from the one the run used')
    providers = study_providers(store, settings, campaign_manifest, model, max_cost)
    comparisons = []
    for record in records:
        data, method = record['data'], record['data']['method']
        capture = store.get(data['capture_id'])
        audit = store.get(data['audit_id'])
        original_audit = None
        if method['category'] in ('patched', 'generated'):
            try:
                original_audit = store.get(data['capture_id'][:-len('-capture')] + '-audit')
            except KeyError:
                original_audit = None
        ident = 'agreement-' + digest({'model': model['id'], 'verification': record['id']})[:16]
        second = verify_interface(store, providers, providers.campaign + '-' + str(run_id), ident, capture, audit,
                                  method['category'], model, original_audit=original_audit)
        comparisons.append({'verification_id': record['id'], 'category': method['category'],
                            'a': {k: method.get(k) for k in ('status', 'windows', 'calls')},
                            'b': {k: second.get(k) for k in ('status', 'windows', 'calls')}})
    rows = providers.ledger.rows(providers.campaign)
    return {'run_id': run_id, 'model_a': records[0]['data'].get('model', {}).get('id'), 'model_b': model['id'],
            'study_campaign': providers.campaign, 'cost_usd': round(sum(r.get('cost') or 0 for r in rows), 6),
            'verifications': len(comparisons), 'agreement': report(comparisons), 'comparisons': comparisons}


def main(argv=None):
    parser = argparse.ArgumentParser(description='Paired decision-model agreement on a run\'s frozen evidence.')
    parser.add_argument('--run', type=int, required=True, help='SQL remediation run id')
    parser.add_argument('--model', required=True, help='Second decision model id (enabled in Models > Decisions)')
    parser.add_argument('--max-cost', type=float, default=0.5, help='Cost cap in USD for the second model')
    parser.add_argument('--output', default='/results/agreement', help='Directory for the JSON report')
    args = parser.parse_args(argv)
    import sys
    sys.path.insert(0, '/app')
    from main import app
    from settings import get_settings
    from .store import Store
    with app.app_context():
        settings = get_settings()
        from .decision_models import decision_choices
        choices = {row['id']: row for row in decision_choices(settings)}
        if args.model not in choices:
            raise SystemExit('Enable the decision model first (Models > Decisions): ' + args.model)
        result = compare_run(Store(app.config.get('HARNESS_ROOT')), settings, args.run, choices[args.model], args.max_cost)
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    path = out / ('run-%d-%s.json' % (args.run, args.model.replace('/', '_')))
    path.write_text(json.dumps(result, indent=2, ensure_ascii=False))
    agreement = result['agreement']
    print('Run %d: %s vs %s, %d verifications, cost %.4f USD' % (args.run, result['model_a'], result['model_b'],
                                                                result['verifications'], result['cost_usd']))
    for level in ('pages', 'windows', 'dimensions'):
        print('  %-10s n=%-4s agreement=%s kappa=%s' % (level, agreement[level]['n'], agreement[level]['agreement'], agreement[level]['kappa']))
    print('Report: %s' % path)


if __name__ == '__main__':
    main()
