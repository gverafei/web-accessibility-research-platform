"""Acquisition-only adapter over native capture, replay, repeat and review contracts.

No RAG corpus, repair worker, remediation run or SQL observation is required.
Automated admission leaves human verification explicitly pending.
"""
import copy
from .contracts import ContractError, budget, digest, number, object_value, public_url, text
from .decision_models import snapshot as decision_snapshot
from .preparation import budget_group, compatible_groups, protocol_bundle

VERSION = 'verified-acquisition-only-v2'


def freeze(store, value, evaluator_runtime, ident):
    """Register an explicit queue and its own budget; never visit or call a model."""
    value = copy.deepcopy(object_value(value, 'acquisition configuration'))
    allowed = {'name', 'study_id', 'seed', 'authorization_reference', 'campaign_cost_limit',
               'budget_group', 'capture_verifier', 'category_review_model', 'repair_budget',
               'review_budget', 'candidates', 'protocol_bundle', 'evaluator', 'partition'}
    if set(value) - allowed:
        raise ContractError('Acquisition-only configuration cannot enable remediation')
    candidates = value.get('candidates')
    if not isinstance(candidates, list) or not 1 <= len(candidates) <= 1000:
        raise ContractError('Freeze an explicit bounded candidate queue')
    for candidate in candidates:
        object_value(candidate, 'candidate')
        text(candidate.get('candidate_id'), 'candidate identifier')
        candidate['url'] = public_url(candidate.get('url'))
    if (len({c['candidate_id'] for c in candidates}) != len(candidates)
            or len({c['url'] for c in candidates}) != len(candidates)):
        raise ContractError('Candidate identifiers and URLs must be unique')
    group = budget_group(value.get('budget_group'))
    ceiling = number(value.get('campaign_cost_limit'), 'acquisition ceiling', 0, 1000000)
    if not group or ceiling > min(group['total_usd'], group['stage_limits'][group['stage']]):
        raise ContractError('Use an approved acquisition budget and cumulative ceiling')
    for campaign in store.list('campaign'):
        old = campaign['data'].get('budget_group')
        if old and old['id'] == group['id'] and not compatible_groups(old, group):
            raise ContractError('Shared acquisition budget limits cannot change')
    models = {key: decision_snapshot(value.get(key))
              for key in ('capture_verifier', 'category_review_model')}
    if not models['capture_verifier'].get('vision'):
        raise ContractError('Capture verification requires a vision-capable Decisions model')
    # One frozen decision model per campaign (Luna Decisions by default; another
    # vision Decisions model only when the evaluation chose it to compare models).
    if len({model['model'] for model in models.values()}) != 1:
        raise ContractError('This acquisition protocol freezes one Decisions model for verification and review')
    limits = {key: budget(value.get(key)) for key in ('repair_budget', 'review_budget')}
    if any(item['max_cost_usd'] > ceiling for item in limits.values()):
        raise ContractError('Acquisition account limits must fit the cumulative ceiling')
    standard = (value.get('evaluator') or {}).get('axe_standard', 'wcag22aa')
    if standard not in ('wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'):
        raise ContractError('Unknown Axe profile')
    partition = value.get('partition', 'development')
    if partition not in ('development', 'validation', 'test'):
        raise ContractError('Unknown acquisition partition')
    if not isinstance(evaluator_runtime, dict) or not evaluator_runtime.get('source_files'):
        raise ContractError('Freeze the observed evaluator runtime before acquisition')
    from .versions import snapshot
    manifest = {key: text(value.get(key), key) for key in
                ('name', 'study_id', 'seed', 'authorization_reference')}
    manifest.update(acquisition_protocol=VERSION, candidates=candidates,
        source={'kind': 'urls', 'urls': [c['url'] for c in candidates], 'count': len(candidates)},
        budget_group=group, campaign_cost_limit=ceiling, **models, **limits,
        evaluator={'axe_standard': standard}, runtime_snapshot=snapshot(),
        evaluator_runtime_sha256=digest(evaluator_runtime), partition=partition,
        capture_only=True, workers=[], conditions=[], repetitions=1,
        evaluation_basis='verified-acquisition-pending-human', analysis={'contrasts': []},
        protocol_bundle=protocol_bundle(value.get('protocol_bundle')))
    manifest['digest'] = digest(manifest)
    row = store.append('campaign', manifest, ident=ident)
    store.append('evaluator_snapshot', evaluator_runtime, ident, ident + '-evaluator-runtime')
    if not store.checkpoint(ident)[0]:
        store.checkpoint(ident, {'status': 'externally_managed', 'stage': 'acquisition', 'pages': [], 'runs': []})
    return row
