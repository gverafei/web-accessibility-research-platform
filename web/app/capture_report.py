"""Present saved acquisition measurements without generating new assessments."""
import json
from pathlib import Path


def read_report(filename, root=Path('/results/raw')):
    path = Path(filename or '')
    if not path.resolve().is_relative_to(root.resolve()) or not path.is_file():
        return {}
    try:
        value = json.loads(path.read_text())
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def visual_verdict(store, result_id):
    with store.connect() as database:
        cases = [store.unpack(row) for row in database.execute(
            "SELECT * FROM records WHERE kind='verification_case' "
            "AND json_extract(payload,'$.application')='acquisition' "
            "AND json_extract(payload,'$.source_id')=? ORDER BY created DESC,id DESC", (result_id,))]
    retired = {row['campaign'] for row in store.list('verification_retirement')}
    excluded = {case for row in store.list('verification_exclusion') for case in row['data'].get('case_ids', [])}
    for case in cases:
        if case['campaign'] in retired or case['id'] in excluded:
            continue
        data = case['data']
        try:
            judgment = store.get(data['verification_id'])
        except KeyError:
            continue
        expected = {binding['id']:binding['hash'] for binding in data.get('bindings', [])}
        value = judgment['data']
        if (judgment['kind'] == 'evidence_verification' and value.get('phase') == 'baseline'
                and expected.get(judgment['id']) == judgment['hash']
                and value.get('capture_id') == data.get('capture_id')
                and value.get('audit_id') == data.get('audit_id')):
            return {'status':value.get('status'), 'rationale':value.get('rationale','')}
    return None


def remediation_source_verdict(store, screenshot_path):
    """Verdict of the source check run by New remediation.

    The harness freezes the acquired page under 'sql-source-<digest>' and keeps
    the acquisition screenshot path in its capture record. The newest baseline
    verification of that source (after any recovery) is the one that decided
    whether repair could start."""
    if not screenshot_path:
        return None
    with store.connect() as database:
        prefixes = source_prefixes(database, screenshot_path)
        verdicts = []
        for prefix in prefixes:
            verdicts += [store.unpack(row) for row in database.execute(
                # '+kind' leaves the choice to the identifier range, far narrower than the kind.
                "SELECT * FROM records WHERE +kind='evidence_verification' AND id>? AND id<? AND id LIKE '%verification' "
                "AND json_extract(payload,'$.phase')='baseline'", prefix_range(prefix))]
    if not verdicts:
        return None
    verdicts.sort(key=lambda record: (record.get('created') or 0, record['id']))
    final = verdicts[-1]['data']
    windows = (final.get('method') or {}).get('windows') or []
    return {'status':final.get('status'), 'rationale':final.get('rationale',''),
            'windows':len(windows), 'admitted_windows':sum(window.get('decision') == 'admitted' for window in windows),
            'attempts':len(verdicts),
            'source':'acquisition' if str(verdicts[-1].get('campaign') or '').startswith('acquisition-verification-') else 'remediation'}


def source_prefixes(database, screenshot_path):
    import re
    return {match[1] for (identifier,) in database.execute(
        "SELECT id FROM records WHERE kind='capture' AND json_extract(payload,'$.screenshot_path')=?",
        (screenshot_path,)) if (match := re.match(r'(sql-source-[0-9a-f]{32})', identifier))}


def prefix_range(prefix):
    """Bounds of the identifiers that start with 'prefix-': unlike LIKE, they can use an index."""
    return prefix + '-', prefix + '.'


def verification_usage(store, screenshot_path):
    """Tokens and USD of the interface verification calls
    for one acquired page, whether made by the acquisition or by New remediation."""
    if not screenshot_path:
        return None
    with store.connect() as database:
        if not database.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='calls'").fetchone():
            return None
        tokens, cost, calls = 0, 0.0, 0
        for prefix in source_prefixes(database, screenshot_path):
            # Calls without a response were never charged and have no usage.
            for spent, price in database.execute(
                    "SELECT COALESCE(input_tokens,0)+COALESCE(output_tokens,0),COALESCE(cost,0) FROM calls "
                    "WHERE logical_key>? AND logical_key<? AND logical_key LIKE '%verification%' "
                    "AND response_id IS NOT NULL", prefix_range(prefix)):
                calls, tokens, cost = calls + 1, tokens + spent, cost + price
    return {'calls': calls, 'tokens': tokens, 'cost_usd': round(cost, 6)} if calls else None


def details(rows, catalogue=None):
    store = None
    if catalogue and (Path(catalogue) / 'catalogue.sqlite3').is_file():
        from harness.store import Store
        store = Store(catalogue)
    for row in rows:
        axe = read_report(row.get('axe_raw_path'))
        lighthouse = read_report(row.get('lighthouse_raw_path'))
        findings = []
        for violation in axe.get('violations', []):
            if not any(tag.startswith('wcag') for tag in violation.get('tags', [])):
                continue
            findings.append({'rule':violation.get('id'), 'description':violation.get('help') or violation.get('description'),
                'impact':violation.get('impact'), 'instances':len(violation.get('nodes', [])),
                'criteria':[tag[4]+'.'+tag[5]+'.'+tag[6:] for tag in violation.get('tags', [])
                            if tag.startswith('wcag') and tag[4:].isdigit() and len(tag)>=7]})
        audits = lighthouse.get('audits', {})
        accessibility_ids = {entry['id'] for entry in lighthouse.get('categories', {}).get('accessibility', {}).get('auditRefs', [])}
        lighthouse_findings = [item for item in audits.values()
            if item.get('score') == 0 and item.get('scoreDisplayMode') not in ('notApplicable','manual')
            and item.get('id') in accessibility_ids]
        row['verification_usage'] = verification_usage(store, row.get('screenshot_path')) if store else None
        from ibm_metrics import findings as ibm_findings
        row['report'] = {'axe_findings':findings, 'lighthouse_findings':lighthouse_findings,
                         'ibm_findings':ibm_findings(row.get('ibm_raw_path')),
                         'visual':(visual_verdict(store, row['id']) or remediation_source_verdict(store, row.get('screenshot_path'))) if store else None}
    completed = [row for row in rows if row.get('status') == 'completed']
    axe_values = [row['axe_wcag_violations'] for row in completed if row.get('axe_wcag_violations') is not None]
    lighthouse_values = [row['lighthouse_score'] for row in completed if row.get('lighthouse_score') is not None]
    return {'completed':len(completed), 'total':len(rows), 'axe_instances':sum(axe_values) if axe_values else None,
            'lighthouse_mean':sum(lighthouse_values)/len(lighthouse_values) if lighthouse_values else None,
            'seconds':sum(float(row.get('execution_seconds') or 0) for row in rows)}
