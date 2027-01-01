"""Applied CSS repairs whose finding is still measured.

3ds.com: ``p.ds-intro { color: #000 }`` was applied and lost to a stronger rule of the page, so
the measured contrast stayed at 3.71. The next prompts listed only rejected operations, and the
model changed the selector instead of the rule's strength.
"""
import re

from bs4 import BeautifulSoup

from harness.patch_persistence import CSS_REPAIRABLE

VERSION = 'ineffective-css-v1'
STATES = re.compile(r':(?:focus-visible|focus-within|focus|hover|active)\b|::(?:before|after)\b')


def _nodes(soup, selector):
    try:
        return {id(node) for node in soup.select(selector)}
    except Exception:  # an unreadable selector is not evidence
        return set()


def ineffective_css(applied, failures, rendered):
    """Applied append_css operations that match an element whose CSS finding persists."""
    rules = []
    for operation in applied or []:
        if operation.get('action') != 'append_css':
            continue
        css = re.sub(r'/\*.*?\*/', '', operation.get('css') or '', flags=re.S)
        selectors = [part.strip() for block in re.finditer(r'([^{}]+)\{', css) for part in block.group(1).split(',')]
        rules.append((operation, [STATES.sub('', part) for part in selectors if part]))
    persistent = []
    for failure in failures or []:
        rule = str(failure.get('rule') or failure.get('id') or '').removeprefix('ibm:')
        if rule in CSS_REPAIRABLE:
            persistent += [(rule, node) for node in failure.get('nodes') or []
                           if len(node.get('target') or []) == 1 and isinstance(node['target'][0], str)]
    if not rules or not persistent or not rendered:
        return []
    soup = BeautifulSoup(rendered, 'html.parser')
    found = []
    for operation, selectors in rules:
        covered = set().union(*(_nodes(soup, part) for part in selectors)) if selectors else set()
        for rule, node in persistent:
            if covered & _nodes(soup, node['target'][0]):
                found.append({'selector': operation.get('selector'), 'css': str(operation.get('css'))[:300],
                              'finding': rule, 'measured': str(node.get('failure') or '')[:200]})
                break
    return found


def feedback(items):
    """Prompt text for the next proposal, or an empty string."""
    if not items:
        return ''
    import json
    return ('Applied CSS without the intended effect: these rules match the element, but its finding is still '
            'measured. Keep the selector. If the measured value did not change, a stronger page rule overrides '
            'it: repeat the rule with !important. If it changed, choose a value that meets the threshold.\n'
            + json.dumps(items, ensure_ascii=False) + '\n')
