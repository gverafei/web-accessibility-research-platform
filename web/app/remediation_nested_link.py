"""One link in place of a button and a link nested in each other.

`<button><a href>Text</a></button>` and its inverse are invalid nesting
with a single task, the link's. The usual repair, one link, was refused because it removes a
native button, and the model proposed it again in every iteration (thinkupthemes.com,
bemobtrcks.com). It is accepted only when the button adds nothing: no form, handler or declared
popup, and no block content (the button may add a few words or an icon around the link,
bemobtrcks.com); the new link keeps destination, text, media, ids, classes and data attributes.
"""
from page_urls import urljoin

import re

from bs4 import BeautifulSoup

INTERACTIVE = 'a[href],button,input,select,textarea,iframe,summary,[tabindex],[contenteditable]'
BEHAVIOR = {'form', 'formaction', 'formmethod', 'formtarget', 'name', 'value', 'disabled', 'command', 'commandfor',
            'popovertarget', 'popovertargetaction', 'aria-controls', 'aria-expanded', 'aria-haspopup', 'aria-pressed'}
LINK_CONTRACT = ('target', 'rel', 'download', 'hreflang')


def _text(node):
    return ' '.join(node.get_text(' ', strip=True).split())


def _list(value):
    return sorted(value) if isinstance(value, list) else value


def _behaves(node):
    return any(key in BEHAVIOR or key.startswith('on') for key in node.attrs)


def nested_pair(node):
    """(button, link) when the node is only a button and a link nested in each other, else None."""
    inside = node.select(INTERACTIVE)
    if len(inside) != 1 or {node.name, inside[0].name} != {'a', 'button'}:
        return None
    button, link = (node, inside[0]) if node.name == 'button' else (inside[0], node)
    if (not link.get('href') or node.find_parent('form') or node.select('video,audio,h1,h2,h3,h4,h5,h6,p,ul,ol,table')
            or any(_behaves(item) for item in (node, *node.find_all(True)))):
        return None
    return button, link


def one_link_reason(node, html, base_url):
    """None when the replacement is that single equivalent link, else what it must keep."""
    button, link = nested_pair(node)
    fragment = BeautifulSoup(html or '', 'html.parser')
    roots = fragment.find_all(True, recursive=False)
    keep = 'a button and a link nested in each other may become one <a> that keeps '
    if len(roots) != 1 or roots[0].name != 'a' or roots[0].select(INTERACTIVE) or _text(fragment) != _text(node):
        return keep + 'the same visible text and contains no other control'
    new = roots[0]
    if urljoin(base_url or '', str(new.get('href') or '')) != urljoin(base_url or '', link['href']):
        return keep + 'the same destination'
    if any(_list(new.get(key)) != _list(link.get(key)) for key in LINK_CONTRACT):
        return keep + 'the link\'s target, rel and download'
    allowed = set(button.attrs) | set(link.attrs) | {'aria-label', 'title'}
    if any(key not in allowed or key in ('role', 'tabindex', 'style') and new.get(key) not in (button.get(key), link.get(key))
           for key in new.attrs) or any(_behaves(item) for item in (new, *new.find_all(True))):
        return keep + 'only attributes the button or the link already had'
    if not set(button.get('class') or []) | set(link.get('class') or []) <= set(new.get('class') or []):
        return keep + 'the classes of both, so styles and scripts still find it'
    ids = {item['id'] for item in (node, *node.find_all(True)) if item.get('id')}
    if not ids <= {item['id'] for item in (new, *new.find_all(True)) if item.get('id')}:
        return keep + 'every id'
    data = {key: value for item in (button, link) for key, value in item.attrs.items() if key.startswith('data-')}
    if any(new.get(key) != value for key, value in data.items()):
        return keep + 'the data attributes of both'
    media = lambda item: [(m.name, m.get('src')) for m in item.select('img,svg,video,picture')]
    return None if media(new) == media(node) else keep + 'the same images'


def _style(value):
    """Measured declarations that can be written in a style sheet."""
    return {name: str(text) for name, text in (value or {}).items()
            if re.fullmatch(r'[a-z-]+', str(name)) and text and not re.search(r'[{}<>;@]', str(text))}


def with_appearance(document, plan, audit, base_url):
    """Attach to each nested-pair replacement the box the evaluator measured for its button.

    Only measurements enter here: whatever the model wrote under that key is dropped."""
    measured = (((audit or {}).get('replay') or {}).get('diagnostics') or {}).get('nested_controls') or {}
    styles = {}
    for item in measured.get('items') or []:
        styles.setdefault((item.get('href'), item.get('text')), _style(item.get('style')))
    soup = BeautifulSoup(document, 'html.parser')
    for operation in plan.get('operations') or []:
        operation.pop('appearance', None)
        if not styles or operation.get('action') != 'replace_element':
            continue
        try:
            nodes = soup.select(str(operation.get('selector') or ''))
        except Exception:  # the safety check reports unreadable selectors
            continue
        pair = nested_pair(nodes[0]) if nodes else None
        style = pair and styles.get((urljoin(base_url or '', pair[1]['href']), ' '.join(nodes[0].get_text().split())))
        if style:
            operation['appearance'] = style
    return plan


def appearance_rule(style):
    """(attribute value, CSS) for the new link; one class-level selector, so later repairs can override it."""
    import hashlib
    css = ' '.join(f'{name}: {value};' for name, value in sorted(_style(style).items()))
    key = hashlib.sha256(css.encode()).hexdigest()[:10]
    return key, f'[data-warp-link="{key}"] {{ {css} }}'
