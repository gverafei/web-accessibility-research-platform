"""Repeated-instance summaries for repair evidence.

The repair prompt shows at most four nodes per rule. On pages where one defect
repeats dozens of times (54 unlabelled SVG icons, a contrast class used across
a menu) the model saw four examples and fixed four instances per candidate.
Each rule now also reports how many instances exist and which start-tag
patterns repeat, so one operation whose selector matches a whole pattern can
repair every instance. Rules of the six WebAIM Million failure types come
first in the bounded evidence list.

v4: the detailed examples show different patterns instead of the first four nodes, each
pattern carries the failure of its example and the colors found, and the instances that
repeat no pattern are listed one by one. Until v3 they were only counted, so the model
repaired about four per candidate (sambad.com #147, 183 to 107 in eight candidates)."""
import re
from collections import OrderedDict

import soupsieve
from bs4 import BeautifulSoup

VERSION = 'repeated-instance-patterns-v4'
MAX_PATTERNS = 24
MAX_SINGLE = 40
EXAMPLES = 4

# The six most common failure types of the WebAIM Million 2026 report.
WEBAIM_RULES = {
    'contrast': {'color-contrast', 'ibm:text_contrast_sufficient'},
    'alternative_text': {'image-alt', 'input-image-alt', 'role-img-alt', 'svg-img-alt', 'area-alt', 'object-alt',
                         'ibm:img_alt_exists', 'ibm:svg_graphics_labelled', 'ibm:img_alt_valid',
                         'ibm:input_image_alt', 'ibm:area_alt_exists', 'ibm:object_text_exists'},
    'form_labels': {'label', 'select-name', 'ibm:input_label_exists', 'ibm:label_content_exists',
                    'ibm:label_ref_valid', 'ibm:label_name_visible'},
    'empty_links': {'link-name', 'ibm:a_text_purpose'},
    'empty_buttons': {'button-name', 'input-button-name', 'ibm:button_name_exists'},
    'document_language': {'html-has-lang', 'html-lang-valid', 'ibm:html_lang_exists', 'ibm:html_lang_valid'},
}
WEBAIM_RULE_IDS = set().union(*WEBAIM_RULES.values())


def webaim_type(rule):
    return next((name for name, rules in WEBAIM_RULES.items() if rule in rules), None)


def prioritize(items, rule_of):
    """Stable order with WebAIM failure types first."""
    return sorted(items, key=lambda item: rule_of(item) not in WEBAIM_RULE_IDS)


def signature(html):
    """Start-tag pattern of a node: tag, role, type and up to three classes.

    It is a valid CSS selector: utility classes such as h-[26px] or md:w-1/2 are
    escaped. Unescaped, the pattern that covered 120 icons of adspower.net could
    not be used, and the model repaired a few icons per candidate."""
    soup = BeautifulSoup(str(html or ''), 'html.parser')
    node = soup.find(True)
    if node is None:
        return None
    # The checkers shorten long attributes with '...': a cut class matches nothing.
    classes = sorted(value for value in node.get('class') or [] if not value.endswith('...'))[:3]
    parts = [node.name]
    for key in ('role', 'type'):
        if node.get(key):
            parts.append(f'[{key}="{node.get(key)}"]')
    parts.extend('.' + soupsieve.escape(value) for value in classes)
    box = node.get('viewbox') or node.get('viewBox')
    if node.name == 'svg' and not classes and box and not box.endswith('...'):
        parts.append(f'[viewBox="{box}"]')
    return ''.join(parts)


def position_free(target):
    """The selector of a node without its positions, so that it matches its siblings too."""
    selector = target[0] if isinstance(target, (list, tuple)) and len(target) == 1 else target
    if not isinstance(selector, str) or ':nth-' not in selector:
        return None
    selector = re.sub(r':nth-(?:child|of-type)\([^)]*\)', '', selector)
    shorter = re.sub(r'^#[^\s>]+ > ', '', selector)
    return shorter if '.' in shorter else selector if re.search(r'[.#\[]', selector) else None


def _grouped(nodes, target_of, html_of):
    """Nodes by usable pattern, in document order; None collects nodes without markup."""
    def color(node):
        return (node.get('computed_style') or {}).get('color') if isinstance(node, dict) else None

    keys = [signature(html_of(node)) for node in nodes]
    colors = {}
    for key, node in zip(keys, nodes):
        colors.setdefault(key, set()).add(color(node))
    groups = OrderedDict()
    for key, node in zip(keys, nodes):
        # A bare tag (p, h2) or a pattern whose instances have different colors is no usable selector:
        # the position-free target takes its place (arterritory.com: 55 texts of two card styles).
        if key is not None and (not re.search(r'[.\[]', key) or len(colors[key]) > 1):
            key = position_free(target_of(node)) or key
        groups.setdefault(key, []).append(node)
    return groups


def examples(nodes, target_of, html_of, limit=EXAMPLES):
    """Nodes shown in full: one of each pattern first, the most repeated patterns before the rest."""
    groups = sorted(_grouped(nodes, target_of, html_of).values(), key=lambda group: -len(group))
    chosen = []
    for depth in range(limit):
        chosen.extend(group[depth] for group in groups if len(group) > depth)
        if len(chosen) >= limit:
            break
    return chosen[:limit]


def summarize(nodes, target_of, html_of, failure_of=lambda node: None, shown=()):
    """Instance count, repeated patterns (count >= 2) and every other instance in brief."""
    def brief(node):
        failure = ' '.join(str(failure_of(node) or '').split())[:240]
        return {'failure': failure} if failure else {}

    repeated, single = [], []
    for key, group in _grouped(nodes, target_of, html_of).items():
        if key is None or len(group) == 1:
            single.extend(group)
            continue
        entry = {'pattern': key, 'count': len(group), 'example_target': target_of(group[0]), **brief(group[0])}
        found = sorted({(node.get('computed_style') or {}).get('color') for node in group if isinstance(node, dict)} - {None})
        if len(found) > 1:
            entry['colors'] = found[:6]
        repeated.append(entry)
    repeated.sort(key=lambda entry: -entry['count'])
    displayed = {id(node) for node in shown}
    single = [node for node in single if id(node) not in displayed]
    result = {'instances_total': len(nodes), 'repeated_patterns': repeated[:MAX_PATTERNS]}
    if single:
        result['other_instances'] = [{'target': target_of(node), 'html': str(html_of(node) or '')[:160], **brief(node)}
                                     for node in single[:MAX_SINGLE]]
    omitted = sum(entry['count'] for entry in repeated[MAX_PATTERNS:]) + len(single[MAX_SINGLE:])
    if omitted:
        result['instances_not_listed'] = omitted
    return result
