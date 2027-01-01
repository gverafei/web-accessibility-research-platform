"""Say which unnamed icons can be hidden, instead of only refusing the others.

The checks that decide whether aria-hidden on an icon conceals something only vetoed proposals. The
model was told that 74 icons had no name, could not tell which were decorative and repaired one to
six per candidate (wishpond.com, raycast.com). The same checks now run before the proposal and each
rule carries the operations that they accept."""
import soupsieve
from bs4 import BeautifulSoup

from remediation_patch_safety import decorative_svg, mixed_icon_reason, named_control_icon

RULES = {'ibm:svg_graphics_labelled', 'svg-img-alt'}


class _One:
    """Gives a single element to checks that expect a document and a selector."""
    def __init__(self, node):
        self.node = node

    def select(self, _selector):
        return [self.node]


def hideable(node):
    return named_control_icon(_One(node), 'svg') or decorative_svg(_One(node), 'svg')


def scoped(soup, nodes, accepts):
    """Selectors for the decorative icons of a pattern that also matches others: the nearest
    ancestor with a class whose icons are all decorative."""
    found, covered = [], set()
    for node in nodes:
        if id(node) in covered or not accepts(node):
            continue
        for parent in list(node.parents)[:8]:
            if parent.name in (None, 'body', 'html', '[document]'):
                break
            options = [f'{parent.name}.{soupsieve.escape(value)} svg' for value in (parent.get('class') or [])[:3]]
            match = next(((option, group) for option in options for group in [soup.select(option)]
                          if all(accepts(item) for item in group)), None)
            if match:
                found.append(match[0])
                covered.update(id(item) for item in match[1])
                break
        if len(found) >= 24:
            break
    return found, covered


def with_icon_repairs(evidence, document):
    """Evidence with ``verified_repairs`` on the icon rules; other rules are returned unchanged."""
    if not any(rule.get('rule') in RULES for rule in evidence or []):
        return evidence
    soup, result = BeautifulSoup(document or '', 'html.parser'), []
    for rule in evidence:
        if rule.get('rule') not in RULES:
            result.append(rule)
            continue
        selectors = [entry.get('pattern') for entry in rule.get('repeated_patterns') or []]
        for node in [*(rule.get('nodes') or []), *(rule.get('other_instances') or [])]:
            target = node.get('target')
            if isinstance(target, list) and len(target) == 1:
                selectors.append(target[0])
        accepted, covered, refused, verdicts = [], set(), [], {}

        def accepts(node):
            if id(node) not in verdicts:
                verdicts[id(node)] = hideable(node)
            return verdicts[id(node)]

        def operation(selector):
            return {'action': 'set_attribute', 'selector': selector, 'name': 'aria-hidden', 'value': 'true'}

        for selector in dict.fromkeys(value for value in selectors if isinstance(value, str) and value):
            try:
                nodes = soup.select(selector)
            except Exception:
                continue
            if not nodes or any(node.name != 'svg' for node in nodes) or all(id(node) in covered for node in nodes):
                continue
            if all(accepts(node) for node in nodes):
                covered.update(id(node) for node in nodes)
                accepted.append(operation(selector))
            else:
                pending = [node for node in nodes if id(node) not in covered and node.get('aria-hidden') != 'true']
                narrower, reached = scoped(soup, pending, accepts)
                accepted.extend(operation(value) for value in narrower)
                covered.update(reached)
                reason = mixed_icon_reason(soup, selector)
                if reason:
                    refused.append({'selector': selector, 'reason': reason})
        extra = {}
        if accepted:
            extra['verified_repairs'] = {'icons': len(covered), 'operations': accepted}
        if refused:
            extra['icons_that_need_a_name'] = refused[:12]
        result.append({**rule, **extra})
    return result
