"""Interface verification of each acquired page, run by the acquisition itself.

The acquisition is verified
(frozen copy versus live acquisition, window by window, with a vision model)
right after the page is captured. The steps and record identities are exactly
those of ``remediation_bridge.Bridge.prepare`` for P1-P3 (``sql-source-<digest>``
over the prepared source, rendered DOM, screenshot and runtime), so a later New
remediation of the same page finds every record already stored and does not
call the model again. Costs are charged to one acquisition campaign per
evaluation (``verified_acquisition.freeze``), with a per-page review budget.
"""
from pathlib import Path

from .contracts import ContractError, digest
from .engine import existing
from .providers import BudgetStop, UncertainCall

VERSION = 'acquisition-interface-verification-v1'
PAGE_LIMIT_USD = 1.0  # a ceiling for bounded reservations, not the expected spend (~US$0.01)
PAGE_SECONDS = 900
PAGE_CALLS = 40


DEFAULT_VERIFIER = 'openai/gpt-6-luna-decisions'


def verifier_choices(settings):
    """Enabled vision decision models that can verify an acquisition (default first)."""
    from .decision_models import catalogue
    choices = [dict(c, name=c['label']) for c in catalogue(settings) if c['enabled'] and c.get('vision')]
    return sorted(choices, key=lambda c: (c['model'] != DEFAULT_VERIFIER, not c.get('is_default')))


def _verifier(settings, model=None):
    """The evaluation's chosen verifier; without one, Luna Decisions as before."""
    from .decision_models import capture_choices
    model = model or DEFAULT_VERIFIER
    options = [c for c in capture_choices(settings) if c.get('vision') and c.get('model') == model]
    choice = next((c for c in options if c.get('is_default')), None) or next(iter(options), None)
    if not choice:
        raise ContractError(f'Enable the {model} vision decision model to verify acquisitions')
    return choice


def campaign(store, environment, settings, experiment, urls):
    """One frozen acquisition campaign per evaluation and protocol; reused on resume.

    The identifier carries the protocol, limits and runtime, so a changed limit
    or code never reuses a campaign frozen under other terms."""
    from .versions import snapshot as runtime_snapshot
    model = experiment.get('verification_model') or None
    terms = {'version': VERSION, 'page_usd': PAGE_LIMIT_USD, 'seconds': PAGE_SECONDS,
             'calls': PAGE_CALLS, 'runtime': runtime_snapshot()['code_digest']}
    if model and model != DEFAULT_VERIFIER:
        terms['verifier'] = model  # the default keeps its earlier identity
    ident = ('acquisition-verification-experiment-' + str(experiment['id']) + '-' + digest(terms)[:12])
    row = existing(store, ident)
    if row:
        return row
    from .verified_acquisition import freeze
    count = max(1, len(urls))
    ceiling = round(PAGE_LIMIT_USD * count, 6)
    verifier = _verifier(settings, model)
    from accessibility_taxonomy.contextual_judge import MIN_OUTPUT_TOKENS
    page_budget = {'max_cost_usd': PAGE_LIMIT_USD, 'max_seconds': PAGE_SECONDS,
                   'max_calls': PAGE_CALLS, 'max_output_tokens': MIN_OUTPUT_TOKENS}
    value = {'name': f"Evaluation {experiment['id']} acquisition verification",
             'study_id': 'a11yresearch-acquisition', 'seed': str(experiment['id']),
             'authorization_reference': f"Nueva adquisición, evaluation {experiment['id']}, verification on",
             'campaign_cost_limit': ceiling,
             'budget_group': {'id': ident, 'stage': 'acquisition', 'total_usd': ceiling,
                              'stage_limits': {'acquisition': ceiling}},
             'capture_verifier': verifier, 'category_review_model': verifier,
             'repair_budget': dict(page_budget, max_calls=1), 'review_budget': page_budget,
             'candidates': [{'candidate_id': 'url-' + str(index), 'url': url} for index, url in enumerate(urls)],
             'evaluator': {'axe_standard': experiment.get('axe_standard') or 'wcag22aa'}}
    return freeze(store, value, environment.runtime(), ident)


def verify_result(store, environment, providers, campaign_row, result, evaluator_config):
    """Return {'status', 'verification_id', 'rationale'} for one stored result.

    Mirrors Bridge.prepare (unbound path, native control state and source
    repeatability required) so every identity matches the remediation's."""
    from remediation_jobs import _snapshot, absolutize_resources
    from .source_preparation import prepare_acquired
    from .source_recovery import recover
    from . import frozen_source
    from .evidence_verifier import verify
    from .capture_admission import assess as admission
    from .versions import snapshot as runtime_snapshot
    cid = campaign_row['id']
    run_label = 'acquisition-result-' + str(result['id'])
    url = result.get('captured_url') or result['url']
    snapshot = _snapshot(result)
    if not snapshot or not result.get('screenshot_path') or not Path(result['screenshot_path']).is_file():
        raise ContractError('The acquisition kept no frozen source or screenshot to verify')
    source = snapshot.read_text(encoding='utf-8', errors='replace')
    rendered = source
    rendered_path = Path(result.get('source_snapshot_path') or '')
    if rendered_path.is_file() and rendered_path != snapshot:
        rendered = rendered_path.read_text(encoding='utf-8', errors='replace')
    source, _preparation = prepare_acquired(source, rendered, url, result['screenshot_path'])
    source = absolutize_resources(source, url)
    screenshot = result['screenshot_path']
    identity = 'sql-source-' + digest({'source': source, 'rendered': rendered,
                                       'screenshot': Path(screenshot).read_bytes().hex(),
                                       'runtime': runtime_snapshot()})[:32]
    capture = existing(store, identity + '-capture') or environment.freeze_source(
        None, url, source, rendered, screenshot, cid, identity + '-capture')
    frozen_source.require_native_reference(capture)
    capture, source, baseline, check = frozen_source.measure(
        store, environment, capture, source, cid, identity, evaluator_config)
    capture, source, baseline, check, repeated = frozen_source.repeat(
        store, environment, capture, source, baseline, check, cid, identity, evaluator_config)
    identity += '-repeatable-' + digest({'capture': capture['id'], 'audit': baseline['id'], 'proof': repeated['id']})[:16]
    visible = admission(source, capture['data'])
    if visible['status'] != 'passed':
        raise ContractError('Not an admitted user-facing page: ' + str(visible['reasons']))
    model = campaign_row['data']['capture_verifier']
    verification = verify(store, providers, run_label, identity + '-verification', capture, baseline, check, model)
    if verification['data']['status'] != 'admitted':
        recovered = recover(store, environment, capture, source, baseline, check, cid, identity, evaluator_config,
                            verification=verification)
        if recovered[0]['id'] != capture['id']:
            capture, source, baseline, check = recovered
            verification = verify(store, providers, run_label, identity + '-rendered-context-verification',
                                  capture, baseline, check, model)
    return {'status': verification['data']['status'], 'verification_id': verification['id'],
            'rationale': verification['data'].get('rationale', '')}


def run(settings, experiment, urls, result, store=None, environment=None, providers=None):
    """Verify one result; never raises for a page defect, only for budget/uncertain calls."""
    from .store import Store
    from .environment import Environment
    from .providers import Providers
    store = store or Store()
    environment = environment or Environment(store)
    environment.viewport = experiment.get('viewport') or '1920x1080'
    environment.browser_identity = experiment.get('browser_identity') or ''
    campaign_row = campaign(store, environment, settings, experiment, urls)
    providers = providers or Providers(store, campaign_row['data'], campaign_row['id'], settings)
    # The pages share a campaign: a call that another page left unanswered must not stop this one.
    if getattr(providers, 'ledger', None):
        providers.ledger.settle_unanswered(campaign_row['id'])
    config = {'axe_standard': experiment.get('axe_standard') or 'wcag22aa',
              'viewport': experiment.get('viewport') or '1920x1080'}
    if environment.browser_identity:
        config['browser_identity'] = environment.browser_identity
    try:
        return verify_result(store, environment, providers, campaign_row, result, config)
    except (BudgetStop, UncertainCall):
        raise
    except (ContractError, ValueError, OSError, KeyError) as error:
        record = store.append('acquisition_failure', {'version': VERSION, 'result_id': result['id'],
                                                       'url': result['url'], 'error': str(error),
                                                       # The evaluator's stage, heap and
                                                       # resource settlement locate a timeout (tradingview.com).
                                                       'evaluator_details': getattr(error, 'evaluator_details', None)},
                              campaign_row['id'])
        return {'status': 'rejected', 'verification_id': record['id'], 'rationale': str(error)}
