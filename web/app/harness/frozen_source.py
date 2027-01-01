"""Measure and admit one frozen page, before any model is called.

The acquisition verification and the remediation run the same steps with the same record
identities, so a remediation finds what the acquisition already stored. Steps: audit of the
frozen document, comparison with the acquired page, one alternative (the rendered DOM) if that
comparison fails, and a second independent audit that must repeat the first.
"""
import copy
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager

from . import source_repeatability
from .contracts import ContractError
from .engine import existing, once
from .source_recovery import recover


def require_native_reference(capture):
    reference = capture['data'].get('native_control_reference')
    if (not isinstance(reference, dict) or reference.get('version') != 'observed-native-control-state-v1'
            or not isinstance(reference.get('records'), list)):
        raise ContractError('Observed native control state is unavailable; refresh the acquisition before remediation. '
                            'No state is inferred from screenshots.')


@contextmanager
def repeat_alongside(store, environment, capture, source, audit_id, campaign, config):
    """Run the repeat audit while the first one runs, when the evaluator has room for both.

    Each audit opens its own browser, so they stay independent. A failure here is not
    reported: ``source_repeatability.verify`` finds no record and repeats the audit itself."""
    if getattr(environment, 'audit_slots', 1) < 2 or existing(store, audit_id):
        yield
        return
    separate = copy.copy(environment)
    separate.wait_sink = None  # Two waits at the same time are discounted once.

    def audit():
        try:
            source_repeatability.repeat_audit(store, separate, capture, source, audit_id, campaign, config)
        except Exception:  # noqa: BLE001 - evidence is only written by a completed audit
            pass
    with ThreadPoolExecutor(1) as pool:
        pool.submit(audit)
        yield


def _repeat_broken_media(store, environment, capture, source, baseline, check, campaign, identity, config):
    """Decoding frozen video is not deterministic: hostinger.com replayed its four videos in one
    audit and broke one in the next. If only that failed, the repeat audit may replace the first;
    it must pass every check by itself."""
    data = check['data']
    if data.get('status') == 'admitted' or set(data.get('reasons') or []) != {'broken_visible_media'}:
        return baseline, check
    repeated = source_repeatability.repeat_audit(store, environment, capture, source, baseline['id'], campaign, config)
    if repeated['data'].get('status') != 'completed':
        return baseline, check
    second = existing(store, identity + '-replay-repeat') or environment.replay_check(
        capture, source, campaign, identity + '-replay-repeat', repeated)
    return (repeated, second) if second['data'].get('status') == 'admitted' else (baseline, check)


def measure(store, environment, capture, source, campaign, identity, config):
    """Return (capture, source, baseline, check) for the frozen page."""
    with repeat_alongside(store, environment, capture, source, identity + '-audit', campaign, config):
        baseline = existing(store, identity + '-audit') or environment.audit(capture, source, campaign, identity + '-audit', config)
        if baseline['data'].get('status') != 'completed':
            raise ContractError('Instrument reproduction failed: ' + str(
                baseline['data'].get('error') or 'Audit incomplete; source remains recoverable'))
    check = existing(store, identity + '-replay') or environment.replay_check(
        capture, source, campaign, identity + '-replay', baseline)
    baseline, check = _repeat_broken_media(store, environment, capture, source, baseline, check, campaign, identity, config)
    return recover(store, environment, capture, source, baseline, check, campaign, identity, config)


def repeat(store, environment, capture, source, baseline, check, campaign, identity, config):
    """Return (capture, source, baseline, check, proof) once two audits agree."""
    proof = source_repeatability.verify(store, environment, capture, source, baseline, campaign, config)
    if proof['data']['status'] != 'admitted':
        rejected = once(store, 'replay_admission', {
            **check['data'], 'status': 'rejected',
            'reasons': list(dict.fromkeys(check['data'].get('reasons', []) + proof['data']['reasons'])),
            'repeatability_id': proof['id']}, campaign, identity + '-repeatability-replay')
        capture, source, baseline, check = recover(
            store, environment, capture, source, baseline, rejected, campaign, identity, config)
        proof = source_repeatability.verify(store, environment, capture, source, baseline, campaign, config)
        if proof['data']['status'] != 'admitted':
            raise ContractError('Frozen source measurements are not repeatable; evidence retained before inference')
    return capture, source, baseline, check, proof
