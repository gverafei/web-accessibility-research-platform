"""Measured targets that exist only in the rendered page.

The patch context reported them as ``no_match``, so the model declined repairs that the CSS
scope guard already admits (hostinger.com, 3ds.com).
"""
import json

from bs4 import BeautifulSoup

from source_counterparts import LIMIT, counterpart

STATUS = 'rendered_only'
RENAMED = 'renamed_at_runtime'
NOTE = ('rendered_only: page scripts create this element, so it is absent from the editable source. '
        'append_css may target it (use its classes or id from rendered_html); every other operation '
        'needs a selector that matches the source.')
RENAMED_NOTE = ('renamed_at_runtime: the source contains this element, but page scripts changed the classes or '
                'attributes its measured selector uses. Use source_selectors in every operation, not the measured selector.')


def annotate(context, rendered, source=None):
    """Mark unmatched selectors that the acquired rendered DOM contains, with their source element if it has one."""
    if not context or not rendered:
        return context
    payload = json.loads(context)
    missing = [item for item in payload.get('selector_evidence') or [] if item.get('status') == 'no_match']
    if not missing:
        return context
    soup = BeautifulSoup(rendered, 'html.parser')
    editable = BeautifulSoup(source, 'html.parser') if source else None
    found = set()
    for item in missing:
        try:
            matches = soup.select(item['selector'])
        except Exception:  # the selector stays unmatched
            continue
        if not matches:
            continue
        item.update(rendered_match_count=len(matches), rendered_html=str(matches[0])[:400])
        located = [counterpart(match, soup, editable) for match in matches[:LIMIT]] if editable else []
        # All or none: a repair of half the instances would be taken for a repair of the finding.
        item['status'] = RENAMED if located and all(located) else STATUS
        if item['status'] == RENAMED:
            item.update(source_selectors=[selector for selector, _ in located], source_html=str(located[0][1])[:400])
        found.add(item['status'])
    if not found:
        return context
    if STATUS in found:
        payload['rendered_only_policy'] = NOTE
    if RENAMED in found:
        payload['renamed_at_runtime_policy'] = RENAMED_NOTE
    return json.dumps(payload, ensure_ascii=False)
