"""IBM Equal Access Accessibility Checker counts: a second violation counter next to Axe.

The evaluator measures every acquisition and every remediation candidate with both
engines in the same document. IBM is a comparator only: acceptance gates, targets and
feedback to the models keep using Axe and Lighthouse. NULL means "not measured" (pages
measured before IBM was added, or an IBM failure, recorded in ibm_error).
"""
import json

RESULT_COLUMNS = {
    'ibm_violations': 'INT NULL',
    'ibm_failed_rules': 'INT NULL',
    'ibm_needs_review': 'INT NULL',
    'ibm_recommendations': 'INT NULL',
    'ibm_score': 'INT NULL',
    'ibm_ruleset': 'VARCHAR(20) NULL',
    'ibm_engine_version': 'VARCHAR(20) NULL',
    'ibm_raw_path': 'TEXT NULL',
    'ibm_error': 'TEXT NULL',
}
TABLES = ('experiment_results', 'remediation_iterations')


def ensure_columns(cursor, ensure_column):
    for table in TABLES:
        for name, definition in RESULT_COLUMNS.items():
            ensure_column(cursor, table, name, definition)
    # The frozen original re-measured by the remediation, beside baseline_axe.
    ensure_column(cursor, 'remediation_runs', 'baseline_ibm', 'INT NULL')
    ensure_column(cursor, 'remediation_runs', 'baseline_ibm_score', 'INT NULL')
    # Optional IBM criterion of the run: NULL keeps IBM a comparator.
    ensure_column(cursor, 'remediation_runs', 'max_ibm', 'INT NULL')
    ensure_column(cursor, 'remediation_runs', 'min_ibm_score', 'INT NULL')
    # Runs without targets improve within their limits (default).
    ensure_column(cursor, 'remediation_runs', 'targets_enabled', 'BOOLEAN NOT NULL DEFAULT 1')


def ensure_comparison_columns(cursor, ensure_column):
    # Comparisons keep their own copy of each member's measurements; fill it from the sources.
    ensure_column(cursor, 'comparison_members', 'ibm_violations', 'INT NULL')
    ensure_column(cursor, 'comparison_members', 'ibm_score', 'INT NULL')
    cursor.execute('''UPDATE comparison_members m JOIN experiment_results r ON r.id=m.source_result_id
                      SET m.ibm_violations=r.ibm_violations,m.ibm_score=r.ibm_score
                      WHERE m.ibm_violations IS NULL AND r.ibm_violations IS NOT NULL''')
    cursor.execute('''UPDATE comparison_members m JOIN remediation_iterations i ON i.id=m.source_remediation_iteration_id
                      SET m.ibm_violations=i.ibm_violations,m.ibm_score=i.ibm_score
                      WHERE m.ibm_violations IS NULL AND i.ibm_violations IS NOT NULL''')


def values(summary):
    """Column values from the evaluator's `ibm` summary (None when not measured)."""
    summary = summary if isinstance(summary, dict) else {}
    count = lambda key: summary[key] if isinstance(summary.get(key), int) and not isinstance(summary.get(key), bool) and summary[key] >= 0 else None
    return {
        'ibm_violations': count('violations'),
        'ibm_failed_rules': count('failed_rules'),
        'ibm_needs_review': count('needs_review'),
        'ibm_recommendations': count('recommendations'),
        'ibm_score': count('score') if (count('score') or 0) <= 100 else None,
        'ibm_ruleset': (summary.get('ruleset') or None),
        'ibm_engine_version': (summary.get('engine_version') or None),
        'ibm_raw_path': summary.get('raw_path') or None,
        'ibm_error': (str(summary['error'])[:2000] if summary.get('error') else None),
    }


def persist(cursor, table, identifier, summary):
    if table not in TABLES:
        raise ValueError('Unsupported IBM metrics table')
    columns = values(summary)
    assignments = ','.join(f'{name}=%s' for name in columns)
    cursor.execute(f'UPDATE {table} SET {assignments} WHERE id=%s', (*columns.values(), identifier))


def copy_iteration(cursor, source_id, target_id):
    """The verified cache serves a stored candidate: its IBM counts travel with it."""
    names = ','.join(f't.{name}=s.{name}' for name in RESULT_COLUMNS)
    cursor.execute(f'UPDATE remediation_iterations t JOIN remediation_iterations s ON s.id=%s SET {names} WHERE t.id=%s',
                   (source_id, target_id))


def reduction(original, final):
    """Percent reduction from original to final (None if either is unmeasured or original is 0)."""
    if original is None or final is None or not original:
        return None
    return round(100 * (original - final) / original, 1)


# --- IBM as criterion and repair feedback ------------------------------------------------
# Current runs set min_ibm_score: the IBM status (0-100, like Lighthouse) must
# reach it. A few earlier runs set max_ibm (violations); they keep that rule.

def min_score(targets):
    """The minimum IBM status of a run or harness manifest, or None."""
    value = (targets or {}).get('min_ibm_score')
    return None if value in (None, '') else int(value)


def max_ibm(targets):
    """Legacy: the maximum IBM violations of an earlier run, or None."""
    value = (targets or {}).get('max_ibm')
    return None if value in (None, '') else int(value)


def criterion(targets):
    """True when IBM decides acceptance for this run (status, or legacy violations)."""
    return min_score(targets) is not None or max_ibm(targets) is not None


def repair_failures(audit, targets):
    """What a stored audit gives a model to repair: Axe findings and, when IBM decides the run, IBM's.

    Audits keep the two apart. A regenerated page that is reworked reads its findings from here:
    without IBM's, tp-link.com/mx was rejected six times for 18 IBM violations nobody had named."""
    failures = list(audit.get('patch_failures') or [])
    if not criterion(targets):
        return failures
    present = {item.get('rule') for item in failures}
    return failures + [item for item in audit.get('ibm_failures') or [] if item.get('rule') not in present]


def describe(targets, symbols=False):
    """The IBM target: 'IBM >= 85%' (or 'IBM status ≥ 85%' with symbols); legacy 'IBM <= 10'."""
    at_least, at_most = ('≥', '≤') if symbols else ('>=', '<=')
    if min_score(targets) is not None:
        return f"{'IBM status' if symbols else 'IBM'} {at_least} {min_score(targets)}%"
    if max_ibm(targets) is not None:
        return f'IBM {at_most} {max_ibm(targets)}'
    return ''


def target_met(ibm, targets, score=None):
    """True when IBM is not a criterion, or the page meets its IBM target."""
    minimum = min_score(targets)
    if minimum is not None:
        return score is not None and score >= minimum
    limit = max_ibm(targets)
    return limit is None or (ibm is not None and ibm <= limit)


def gap(ibm, targets, normalized=True, score=None):
    """Distance to the IBM target (0 when off or met); an unmeasured page is one full step away.

    The status gap is in points, divided by 100 when normalized, as Lighthouse's is."""
    minimum = min_score(targets)
    if minimum is not None:
        if score is None:
            return 1.0 if normalized else float(minimum)
        short = max(0.0, float(minimum) - float(score))
        return short / 100 if normalized else short
    limit = max_ibm(targets)
    if limit is None:
        return 0.0
    if ibm is None:
        return 1.0 if normalized else float(max(1, limit))
    excess = max(0.0, float(ibm) - limit)
    return excess / max(1, limit) if normalized else excess


def css_from_xpath(xpath):
    """IBM reports /html[1]/body[1]/div[2]; XPath indexes count same-tag siblings, as nth-of-type does."""
    if not xpath or not xpath.startswith('/'):
        return None
    parts = []
    for step in xpath.strip('/').split('/'):
        name, _, index = step.partition('[')
        if not name or not name.replace('-', '').isalnum():
            return None  # SVG namespaces, text nodes or shadow roots: no exact CSS equivalent.
        index = index.rstrip(']')
        parts.append(name if name in ('html', 'body', 'head') else f'{name}:nth-of-type({int(index or 1)})')
    return ' > '.join(parts)


def element_key(html):
    """An element identity from its opening tag: name plus attributes, order-free.

    Axe and IBM print the same element with different selectors and attribute
    order, so selectors cannot tell when both report it."""
    import re
    match = re.match(r'\s*<([a-zA-Z0-9-]+)([^>]*)>', str(html or ''))
    if not match:
        return None
    attributes = re.findall(r'([\w:.-]+)\s*=\s*"([^"]*)"', match.group(2))
    return match.group(1).lower(), tuple(sorted(attributes))


def axe_criteria(axe_raw_path):
    """(element, WCAG criterion) pairs that Axe already reports, from its raw result."""
    import re
    from pathlib import Path
    try:
        violations = json.loads(Path(axe_raw_path or '').read_text(encoding='utf-8')).get('violations') or []
    except (OSError, ValueError, AttributeError):
        return set()
    pairs = set()
    for violation in violations:
        criteria = {'.'.join(match) for tag in violation.get('tags') or []
                    for match in re.findall(r'^wcag(\d)(\d)(\d+)$', str(tag))}
        for node in violation.get('nodes') or []:
            key = element_key(node.get('html'))
            pairs.update((key, criterion) for criterion in criteria if key)
    return pairs


def failure_evidence(raw_path, limit=30, axe_raw_path=None):
    """IBM violations (VIOLATION/FAIL) grouped by rule, in the shape of axe_failure_evidence.

    With axe_raw_path, an element Axe already reports for the same WCAG
    criterion is left out: the model sees each barrier once."""
    from pathlib import Path
    path = Path(raw_path or '')
    if not path.is_file():
        return []
    try:
        items = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return []
    known = axe_criteria(axe_raw_path) if axe_raw_path else set()
    grouped = {}
    for item in items if isinstance(items, list) else []:
        if (item.get('value') or [None, None])[:2] != ['VIOLATION', 'FAIL']:
            continue
        key = element_key(item.get('snippet'))
        criteria = {str(value).split()[0] for value in item.get('wcag') or []}
        if key and any((key, criterion) in known for criterion in criteria):
            continue
        rule = grouped.setdefault(item.get('ruleId'), {
            'rule': 'ibm:' + str(item.get('ruleId')), 'impact': 'violation', 'source': 'IBM Equal Access',
            'wcag': item.get('wcag') or [], 'help': str(item.get('message') or '')[:300], 'nodes': []})
        selector = css_from_xpath((item.get('path') or {}).get('dom'))
        rule.setdefault('_all', []).append({
            'target': [selector] if selector else [], 'xpath': (item.get('path') or {}).get('dom'),
            'html': str(item.get('snippet') or ''), 'failure': str(item.get('message') or '')[:500],
            **{key: item[key] for key in ('computed_style', 'ancestor_styles') if item.get(key)}})
    from evidence_patterns import examples, prioritize, summarize, webaim_type
    rules = prioritize(list(grouped.values()), lambda entry: entry['rule'])
    for rule in rules:
        found = rule.pop('_all')
        target_of, html_of = (lambda node: node['target']), (lambda node: node['html'])
        shown = examples(found, target_of, html_of)
        rule['nodes'] = [{**node, 'html': node['html'][:500]} for node in shown]
        rule.update(summarize(found, target_of, html_of, lambda node: node['failure'], shown))
        if webaim_type(rule['rule']):
            rule['webaim_type'] = webaim_type(rule['rule'])
    from harness.contracts import valid_unicode
    return valid_unicode(rules[:limit])


def guideline(standard):
    """The IBM guideline used for an acquisition standard, as the IBM checker names it."""
    import re
    match = re.match(r'^wcag2(\d)(a{1,2})$', standard or 'wcag22aa')
    if not match:
        return 'WCAG 2.2 (A, AA)'
    return f"WCAG 2.{match.group(1)} ({'A, AA' if match.group(2) == 'aa' else 'A'})"


def findings(raw_path, root='/results/raw'):
    """IBM results of one page grouped by rule and category, for the evaluation report."""
    from pathlib import Path
    path, base = Path(raw_path or ''), Path(root)
    if not path.is_file() or not path.resolve().is_relative_to(base.resolve()):
        return {}
    try:
        items = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    categories = {'violations': [], 'needs_review': [], 'recommendations': []}
    grouped = {}
    for item in items if isinstance(items, list) else []:
        kind, outcome = (list(item.get('value') or []) + [None, None])[:2]
        category = ('violations' if kind == 'VIOLATION' and outcome == 'FAIL' else
                    'needs_review' if kind == 'VIOLATION' and outcome in ('POTENTIAL', 'MANUAL') else
                    'recommendations' if kind == 'RECOMMENDATION' and outcome != 'PASS' else None)
        if not category:
            continue
        key = (category, item.get('ruleId'))
        if key not in grouped:
            grouped[key] = {'rule': item.get('ruleId'), 'description': str(item.get('message') or '')[:300],
                            'criteria': sorted({entry.split(' ')[0] for entry in item.get('wcag') or []}),
                            'instances': 0}
            categories[category].append(grouped[key])
        grouped[key]['instances'] += 1
    for rows in categories.values():
        rows.sort(key=lambda row: -row['instances'])
    return categories
