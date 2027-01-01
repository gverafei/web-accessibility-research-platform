"""The editable element behind a measured one whose selector only matches the rendered page.

Page scripts rename classes and rewrite attributes of elements that the source does contain: on
sat.services the theme turns et_animated into et_had_animation when an entrance effect ends, and an
address protected by Cloudflare is decoded while loading. Those elements were reported as created by
scripts, so valid repairs were refused and the patch policies were retired.

The counterpart is reached by position from the closest container that both documents name once. It is
accepted only when every step has the same children and the element has the same outline, text and
identifying attributes; with any doubt there is none, because a label on the wrong link is worse.
"""
import re

IDENTIFIER = re.compile(r'^-?[A-Za-z_][\w-]*$')
IDENTIFYING = ('href', 'src', 'id', 'name', 'type', 'value', 'for', 'action')
PROTECTED = re.compile(r'/cdn-cgi/l/email-protection#([0-9a-fA-F]{4,})$')
LIMIT = 10


def _tags(element):
    return [child.name for child in element.find_all(True, recursive=False)]


def _outline(element):
    return [child.name for child in element.find_all(True)]


def _text(element):
    return ' '.join(element.get_text(' ').split())


def _decoded(value):
    """Cloudflare writes an address as hexadecimal bytes combined with the first one."""
    match = PROTECTED.search(value)
    if not match or len(match[1]) % 2:
        return value
    data = bytes.fromhex(match[1])
    return 'mailto:' + bytes(byte ^ data[0] for byte in data[1:]).decode('utf-8', 'replace')


# An identifier a script draws at random on each load (saojoaofarmacias.com.br: slider-items-xorkcz6 in the
# rendered page, slider-items-nfwj2mj in the source): a fixed prefix and a token of letters and digits.
GENERATED = re.compile(r'^(.*[-_])([a-z0-9]{5,12})$')


def _generated(rendered, source):
    a, b = GENERATED.match(rendered or ''), GENERATED.match(source or '')
    return bool(a and b and a[1] == b[1] and len(a[2]) == len(b[2]) and a[2] != b[2]
                and any(c.isdigit() for c in a[2] + b[2]))


def _same(rendered, source):
    if rendered.name != source.name or _outline(rendered) != _outline(source) or _text(rendered) != _text(source):
        return False
    # A lazy image keeps its address in another attribute (data-src) until a script moves it.
    values = {_decoded(value) for value in source.attrs.values() if isinstance(value, str)}
    return all(rendered[name] in values or (name == 'id' and _generated(rendered[name], source.get('id')))
               for name in IDENTIFYING if rendered.has_attr(name))


def counterpart(element, rendered, source):
    """(selector, element) in the source for an element of the rendered page, or None."""
    steps, node = [], element
    while node is not None and node.name not in ('html', '[document]'):
        names = ['#' + node['id']] if IDENTIFIER.match(node.get('id') or '') else []
        names += ['.' + name for name in node.get('class') or [] if IDENTIFIER.match(name)]
        for name in names:
            found = source.select(name, limit=2)
            if len(found) != 1 or len(rendered.select(name, limit=2)) != 1 or found[0].name != node.name:
                continue
            target, live = found[0], node
            for tag, position in steps:
                if _tags(live) != _tags(target):
                    target = None
                    break
                live = live.find_all(tag, recursive=False)[position]
                target = target.find_all(tag, recursive=False)[position]
            if target is not None and _same(element, target):
                return ' > '.join([name] + [f'{tag}:nth-of-type({position + 1})' for tag, position in steps]), target
        parent = node.parent
        if parent is None:
            return None
        peers = parent.find_all(node.name, recursive=False)
        steps.insert(0, (node.name, next(i for i, peer in enumerate(peers) if peer is node)))
        node = parent
    return None
