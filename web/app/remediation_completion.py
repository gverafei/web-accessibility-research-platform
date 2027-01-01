"""Keep research target attainment separate from result availability."""


def measurable_noop(patch_result):
    """Recognize a valid empty patch, separately from rejected operations."""
    return (isinstance(patch_result, dict) and patch_result.get('applied') == []
            and patch_result.get('skipped') == [])


def unchanged_proposal(parent, candidate, patch_result, mutations=()):
    """Skip another audit of the measured parent, never of a changed page.

    Parsing an empty patch can reserialize HTML. With no applied operations or
    deterministic mutations, preserve the exact parent instead of that artifact.
    Invalid/rejected operations retain their separate output-contract handling.
    """
    if not isinstance(patch_result, dict) or patch_result.get('skipped'):
        return False
    return parent == candidate or (measurable_noop(patch_result) and not mutations)


NOOP_FEEDBACK = (
    'The last proposal made no effective edit. The existing measured document '
    'and findings remain current; no new audit or candidate was created. '
    'Inspect the affected control and its existing attributes before concluding '
    'that no bounded repair is possible. Respect every intervention permission; '
    'do not use class changes to bypass forbidden CSS or conceal a defect.'
)



def proposed_operations(patch_result):
    """Operations the executor accepted, with or without an effect on the document."""
    result = patch_result or {}
    return [*(result.get('applied') or []), *(result.get('unchanged') or [])]


def script_added_attributes(operations, source, rendered):
    """Attribute removals that cannot work: a page script adds the attribute at run time.

    hel.fi: Axe reported an aria-expanded that a search script sets. The model removed
    it from the editable source, where it does not exist, six times in a row."""
    removals = [op for op in operations or () if isinstance(op, dict) and op.get('action') == 'remove_attribute']
    if not removals:
        return []
    from bs4 import BeautifulSoup
    editable, live = BeautifulSoup(source or '', 'html.parser'), BeautifulSoup(rendered or '', 'html.parser')
    found = []
    for op in removals:
        try:
            before, after = editable.select(op['selector']), live.select(op['selector'])
        except Exception:
            continue
        if before and not any(node.has_attr(op['name']) for node in before) and any(node.has_attr(op['name']) for node in after):
            found.append({'selector': op['selector'], 'name': op['name']})
    return found


def script_added_feedback(found):
    if not found:
        return ''
    import json
    return ('\nA page script adds these attributes at run time; they are not in the editable source, so removing them has no '
            'effect: ' + json.dumps(found, ensure_ascii=False) + '. Do not propose that removal again. Either add to the element '
            'the native semantics that make the attribute valid, complete with every related attribute its role requires, '
            'or repair a different finding.')


REPEATED_PROPOSAL_FEEDBACK = (
    'This proposal reproduces HTML already measured in this run. Its earlier '
    'measurements are retained; no new audit or evaluated candidate was created. '
    'The current best page is unchanged. Choose a different bounded repair '
    'grounded in its pending findings instead of repeating the same output.'
)


def achieved_feedback(axe_findings, lighthouse_findings):
    rules=', '.join(str(item.get('rule') or item.get('id') or 'unclassified') for item in axe_findings) or 'none reported'
    return ('Automated targets achieved; this does not certify absence of accessibility barriers. '
            f'Remaining Axe rules: {rules}. Lighthouse audit findings: {len(lighthouse_findings)}.')


def completion_status(accepted, evaluated_count, review_policy, targets_achieved):
    if accepted:
        return 'accepted'
    if not evaluated_count:
        return 'failed'
    if review_policy == 'automated':
        return 'completed_with_warnings'
    return 'review_not_achieved' if targets_achieved else 'metrics_not_achieved'


def retain_interrupted_result(best_evaluated_iteration, review_policy, provider_failure, admitted_candidate=False):
    """Only retain committed measured results; never bypass specialist review.

    admitted_candidate: the run already holds a candidate that passed every check, so a later error
    of any kind does not discard it (raycast.com lost IBM 6 and 0 to one refused request)."""
    return bool(best_evaluated_iteration and review_policy == 'automated' and (provider_failure or admitted_candidate))


DYNAMIC_CONTINUATION_VERSION = 'dynamic-continuation-v3'

def refinement_potential(previous, quality, retention, syntax_passed=True):
    """Measured progress permits another attempt, never candidate promotion."""
    if not previous or not syntax_passed:
        return []
    reasons = []
    if quality < previous['quality']:
        reasons.append('accessibility_progress')
    for key in ('text_percent', 'links_percent', 'images_percent', 'dynamic_images_percent'):
        before = previous['retention'].get(key)
        after = retention.get(key)
        if before is not None and after is not None and after > before:
            reasons.append(key + '_progress')
    return reasons


def localized_syntax_recovery(previous, quality, assessment, already_used=False):
    """One corrective opportunity for measured progress, without retaining invalid HTML."""
    if already_used or not previous or quality >= previous['quality']:
        return False
    checks = assessment.get('checks', {})
    errors = checks.get('syntax_nonregression', {}).get('introduced', [])
    return (checks.get('audit') == 'completed'
            and checks.get('observable_preservation', {}).get('status') == 'passed'
            and (checks.get('capture_verification') or {}).get('status') == 'admitted'
            and 0 < len(errors) <= 3
            and all(e.get('selector') and e.get('rule') in
                    ('element-permitted-parent', 'element-permitted-content') for e in errors))


def initial_progress(quality):
    """The audited source is the first comparable accessibility observation."""
    return {'quality':quality,'retention':{}}
