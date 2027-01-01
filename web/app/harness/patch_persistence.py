"""Detect patches that the page's own scripts overwrite on replay.

Some pages (e.g. Vue/React hydration, carousels) re-render parts of the DOM when their scripts
run, dropping attributes a patch set in the HTML. The audit then measures the original defects
and patching cannot make progress (hostinger: logo SVGs patched with aria-hidden, absent in the
audited DOM). This compares each applied set_attribute operation with the DOM the evaluator
rendered and audited.
"""
import json
import re

from bs4 import BeautifulSoup

from source_counterparts import counterpart

VERSION = 'patch-persistence-v2'
# v2: only operations on elements inside <body> count. Frameworks manage <head> themselves
# (gitee.com: Next.js rewrote a patched <meta name="viewport" data-next-head>), and one lost
# head tag had retired every patch policy for the run; it says nothing about the interface.
# Fully positional paths are left out too (statuspage.io), as in unreachable_findings.
HEAD_TAGS = {'head', 'meta', 'title', 'link', 'base', 'style', 'script', 'noscript'}
POSITIONAL = re.compile(r'^\s*html\s*>\s*body(?::nth-of-type\(\d+\))?(\s*>\s*[a-z0-9-]+(:nth-of-type\(\d+\))?)*\s*$', re.I)
# Loss counts as systematic when at least this share of checked operations is gone.
LOST_SHARE = 0.5


def check(operations, rendered_html):
    """Return how many applied attribute patches survive in the audited DOM."""
    checked = [op for op in operations or ()
               if op.get('action') == 'set_attribute' and op.get('selector') and op.get('name')]
    if not checked or not rendered_html:
        return None
    soup = BeautifulSoup(rendered_html, 'html.parser')
    lost, counted = [], []
    for op in checked:
        if re.match(r'^\s*(?:html\s*>\s*)?(head|meta|title|link|base)\b', op['selector'], re.I):
            continue
        # A fully positional path resolves to whatever element now sits there; scripts that
        # insert elements shift it (statuspage.io), so a miss is not evidence of overwriting.
        if POSITIONAL.match(op['selector']):
            continue
        try:
            nodes = soup.select(op['selector'])
        except Exception:  # selector syntax the parser cannot read: not evidence of loss
            continue
        if nodes and all(node.name in HEAD_TAGS or node.find_parent('head') is not None for node in nodes):
            continue
        counted.append(op)
        value = op.get('value')
        kept = any(node.get(op['name']) is not None and
                   (value is None or str(node.get(op['name'])) == str(value)
                    or (isinstance(node.get(op['name']), list) and ' '.join(node.get(op['name'])) == str(value)))
                   for node in nodes)
        if not kept:
            lost.append({'selector': op['selector'][:200], 'name': op['name'], 'matched_elements': len(nodes)})
    if not counted:
        return None
    systematic = bool(lost) and len(lost) >= max(1, LOST_SHARE * len(counted))
    return {'version': VERSION, 'checked': len(counted), 'lost': len(lost),
            'examples': lost[:6], 'systematic': systematic}


def feedback(result):
    """Prompt text once page scripts discarded attribute patches (hostinger.com).

    The model repeated the same aria-hidden after the page had re-rendered it away.
    """
    lost = [item for item in (result or {}).get('examples') or [] if isinstance(item, dict)]
    if not lost:
        return ''
    return ('Page scripts re-render these elements and discarded the attributes a previous patch set: '
            + json.dumps(lost, ensure_ascii=False)
            + '. Do not propose those attribute changes again, with this or an equivalent selector. Style rules '
              'survive re-rendering: repair the remaining contrast and target-size findings with append_css.\n')


# A class token with CSS escapes (Tailwind arbitrary values such as .rounded-\[var\(--x\)\]).
ESCAPED_CLASS = re.compile(r'\.(?:\\.|[^\s>+~.#\[:\\])*\\.(?:\\.|[^\s>+~.#\[:\\])*')
ATTRIBUTE = re.compile(r'(?<!\\)\[(?:[^\]"\']|"[^"]*"|\'[^\']*\')*\]')
STRUCTURAL = re.compile(r':nth-(?:child|of-type|last-child|last-of-type)\([^)]*\)')


def relaxed(selector):
    """The selector without attribute filters and structural positions.

    Axe and IBM name rendered elements, sometimes by attributes page scripts add at run time
    (space.com: cmp-ltrk-idx on tracked links), by escaped utility classes, or by positions
    scripts shift. The element is in the editable source when its tags, ids and classes still match there.
    """
    plain = STRUCTURAL.sub('', ATTRIBUTE.sub('', ESCAPED_CLASS.sub('', selector)))
    # A compound left empty by the removals ("> > img") becomes a universal step.
    plain = re.sub(r'(^|[>+~])\s*(?=[>+~]|$)', r'\1 * ', plain).strip()
    return plain or selector


# Findings a stylesheet rule repairs: it applies to script-created elements too.
CSS_REPAIRABLE = {'color-contrast', 'color-contrast-enhanced', 'link-in-text-block', 'target-size',
                  'text_contrast_sufficient', 'target_spacing_sufficient'}


def unreachable_findings(audit, source, rendered=None):
    """Measured findings whose elements are absent from the editable source.

    Elements created by page scripts at run time (lencr.org: autoanchor.js adds the heading
    links Axe reports without a name) exist only in the rendered DOM, so no patch can target
    them. Findings inside embedded documents (multi-part targets) are left out: no policy
    edits those, and findings a CSS rule repairs count as reachable. With the rendered page, an
    element whose classes scripts only renamed is found in the source too. Returns None when nothing measurable remains in the main document.
    """
    targets = []
    styled = set()

    def css_repairable(failure):
        rule = str(failure.get('id') or failure.get('rule') or '').removeprefix('ibm:')
        return rule in CSS_REPAIRABLE

    for failure in audit.get('failures') or []:
        for node in failure.get('nodes') or []:
            target = node.get('target') or []
            if len(target) == 1 and isinstance(target[0], str):
                targets.append(target[0])
                if css_repairable(failure):
                    styled.add(len(targets) - 1)
    for failure in audit.get('ibm_failures') or []:
        for node in failure.get('nodes') or []:
            target = node.get('target') or []
            if len(target) == 1 and isinstance(target[0], str) and ' iframe' not in target[0]:
                targets.append(target[0])
                if css_repairable(failure):
                    styled.add(len(targets) - 1)
    # A fully positional path from the root (IBM: "html > body > div:nth-of-type(4) > ...") is
    # measured in the rendered DOM; elements scripts insert shift those positions, so a miss
    # in the source says nothing about the target itself (aol.com). Only selectors that name
    # the element (id, class, attribute) are evidence.
    targets = [(t, i in styled) for i, t in enumerate(targets) if not POSITIONAL.match(t)]
    if not targets or not source:
        return None
    soup = BeautifulSoup(source, 'html.parser')
    live = BeautifulSoup(rendered, 'html.parser') if rendered else None

    def renamed(selector):
        element = live.select_one(selector) if live else None
        return element is not None and counterpart(element, live, soup) is not None

    missing = []
    for selector, repaired_by_css in targets:
        try:
            if not repaired_by_css and soup.select_one(selector) is None and soup.select_one(relaxed(selector)) is None \
                    and not renamed(selector):
                missing.append(selector[:200])
        except Exception:  # unreadable selector: not evidence either way
            continue
    systematic = len(missing) >= max(1, LOST_SHARE * len(targets))
    return {'version': 'unreachable-findings-v5', 'targets': len(targets), 'missing': len(missing),
            'examples': missing[:6], 'systematic': systematic}
