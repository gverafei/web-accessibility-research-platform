"""Functional non-regression of a candidate against its original.

The candidate-local checks in candidate_admission judge the candidate alone, so a
defect already present in the original (a broken image, a script error) would fail
every candidate. Here only what the candidate introduces counts, compared with every
replay of the original in the same frozen environment (baseline and repeatability
audits). A regression keeps the candidate from becoming the retained result.
"""
import json
import re

from page_urls import urljoin
from . import rendered_content


VERSION = 'functional-non-regression-v10'
KEYBOARD_VERSION = 'keyboard-traversal-v3'
# v2 resumes after a focus lost to <body> mid-page; v3 names a field by its label, not its value.
KEYBOARD_VERSIONS = ('keyboard-traversal-v1', 'keyboard-traversal-v2', KEYBOARD_VERSION)
THRESHOLDS = {'keyboard_reach_coverage': .9, 'keyboard_minimum_original_stops': 3}
# Errors raised by the measuring instrument, not by the page. A challenge widget waits for its own
# server, which a replay without network never answers: its timeout appears or not depending on how
# long each measurement takes (milkywayidle.com, the same candidate passed and failed).
INSTRUMENT = re.compile(r'^(Frozen routing|Protocol error|Execution context was destroyed|Target closed|(re|h)captcha timeout)', re.I)


def _message(text):
    text = re.sub(r'https?://\S+|[\w./-]+\.m?js\b', 'URL', str(text))
    return re.sub(r'\d+', '#', text).strip()[:200]


def script_errors(transport):
    """Page errors with the shape of a real message; random tokens and instrument errors are excluded."""
    return {_message(m) for m in (transport or {}).get('script_errors') or []
            if ' ' in str(m).strip() and not INSTRUMENT.match(str(m).strip())}


def _family(message):
    """A read of null or undefined without the property name.

    interia.pl destroys a video player that its scripts keep polling: each replay, the original's
    included, reports 'muted', 'paused', 'currentTime' or 'pause' depending on the moment, and two
    candidates that improved the page were rejected for a property the original had not reported."""
    return re.sub(r"(of (?:null|undefined)) \((reading|setting) '[^']*'\)", r"\1 (\2)", message)


def _keyboard(transport):
    value = (transport or {}).get('keyboard_traversal') or {}
    return value if value.get('version') in KEYBOARD_VERSIONS and not value.get('error') else None


def _visible(transport):
    return (transport or {}).get('visible') or {}


def _kind(key):
    tag, kind = (str(key).upper().split('|') + [''])[:2]
    # type="button" added to a <button>, or a <button> in place of an input button, is the same control.
    if tag == 'BUTTON' or (tag == 'INPUT' and kind in ('BUTTON', 'SUBMIT', 'RESET', 'IMAGE')):
        return 'BUTTON|'
    return tag + '|' + ('' if kind == 'TEXT' and tag == 'INPUT' else kind)


NATIVE = ('A', 'BUTTON', 'INPUT', 'SELECT', 'TEXTAREA', 'SUMMARY', 'AUDIO', 'VIDEO', 'IFRAME', 'OBJECT', 'EMBED')


def _made_native(original, candidate):
    """A named control built on a generic element (an image or a span with tabindex) that is now a link
    or a button. It is the right repair, and what the feedback asks for: tp-link.com/mx kept being
    rejected for the image "Soporte" after four candidates had added the link "Soporte"."""
    name = _name(original)
    return (bool(name) and _kind(original).split('|')[0] not in NATIVE and _kind(candidate) in ('A|', 'BUTTON|')
            and _same_name(name, _name(candidate)))


# A long accessible name repeated by several Tab stops is the same item
# rendered several times (carousel clones); short names ("1", "Read more") stay distinct.
CLONE_NAME_MIN_CHARS = 15


def _destination(value):
    """A destination that identifies a link; script and empty-fragment links share one value."""
    value = str(value or '')
    return None if not value or value.endswith('#') or value.lower().startswith('javascript:') else value


def distinct_stops(stops, destinations=None, nested=None):
    """Original Tab stops with repeated clones counted once.

    Clones are stops repeating a long name, or named links repeating both name and destination:
    apptimize.com renders seven copies of a strip of short links, and the candidates that took
    the copies out of the Tab order, a correct repair, were rejected for lost keyboard reach."""
    seen, seen_links, kept = set(), set(), []
    for index, key in enumerate(stops or []):
        name = str(key).split('|', 2)[-1].strip()
        destination = _destination(destinations[index]) if destinations and index < len(destinations) else None
        if len(name) >= CLONE_NAME_MIN_CHARS and key in seen:
            continue
        if name and destination and (key, destination) in seen_links:
            continue
        # A button and the link nested in it are two consecutive stops of one task; the repair leaves one.
        pair = kept and index and stops[index - 1] == kept[-1] and {_kind(key)[:2], _kind(kept[-1])[:2]} == {'A|', 'BU'}
        if pair and (index in nested if nested is not None else name and _name(kept[-1]) == name.casefold()):
            if _kind(key) == 'A|':
                kept[-1] = key
                seen.add(key)
                seen_links.add((key, destination))
            continue
        seen.add(key)
        seen_links.add((key, destination))
        kept.append(key)
    return kept


def inventory(stops, destinations=None, nested=None):
    """Keyboard inventory of a page: distinct stops by control kind."""
    kept = distinct_stops(stops, destinations, nested)
    tags = [str(key).split('|', 1)[0].upper() for key in kept]
    return {'stops': len(stops or []), 'distinct_stops': len(kept), 'links': tags.count('A'),
            'buttons': tags.count('BUTTON'),
            'form_fields': sum(tag in ('INPUT', 'SELECT', 'TEXTAREA') for tag in tags),
            'other': sum(tag not in ('A', 'BUTTON', 'INPUT', 'SELECT', 'TEXTAREA') for tag in tags)}


def _name(key):
    return str(key).split('|', 2)[-1].strip().casefold()


def _same_name(original, candidate):
    """Containment, or at least 75 % of the longer name's words shared (bbc.co.uk: a patch
    dropped the visually hidden prefix "Audio:" and a dash from 21 podcast links; whatsapp.net:
    "Learn about messaging" -> "Learn more" shares 1 of 3 words and is still a loss)."""
    if not original:
        return True
    if not candidate:
        return False
    if original in candidate or candidate in original:
        return True
    a, b = set(re.findall(r'\w+', original)), set(re.findall(r'\w+', candidate))
    return bool(a and b) and len(a & b) / max(len(a), len(b)) >= 0.75


def keyboard_unreached(original, candidate):
    """Original Tab stops without a counterpart in the candidate.

    A stop matches first by its exact key (tag|type|accessible label). An original stop
    without a name may then match a remaining candidate stop of the same kind (tag|type),
    because remediation is expected to add names (an unnamed button becomes "Show
    password"), and a named one a stop of its kind with the same name in other words
    (_same_name: a repair that extends "Read more" or drops a hidden prefix), or the link or
    button that replaces a generic element (_made_native). A named stop no longer
    matches any stop of its kind; on a regenerated portal 250 new links had "covered" 250
    different original links."""
    pool = list(candidate)
    missing = []
    for key in original:
        if key in pool:
            pool.remove(key)
        else:
            missing.append(key)
    unmatched = []
    for key in missing:
        name = _name(key)
        same = next((other for other in pool if _kind(other) == _kind(key) and _same_name(name, _name(other))), None)
        same = same or next((other for other in pool if _made_native(key, other)), None)
        if same is None:
            unmatched.append(key)
        else:
            pool.remove(same)
    return unmatched


NAVIGATION = {'nav', 'header'}


def _address(href, base=''):
    """An address to compare: absolute, without a trailing slash; None when it leads nowhere."""
    href = str(href or '').strip()
    if not href or href.startswith('#') or not _destination(href):
        return None
    value = urljoin(base or '', href)
    return value.rstrip('/') if value.lower().startswith(('http:', 'https:')) else None


def _menu_addresses(opener, soup, base):
    """Addresses in the menu an opener shows, or an empty set when it opens no menu of links."""
    if opener.get('role') == 'tab' or (opener.name == 'a' and _address(opener.get('href'), base)):
        return set()
    declared = opener.get('aria-expanded') is not None or opener.get('aria-haspopup') not in (None, 'false', 'dialog')
    in_navigation = opener.find_parent(lambda node: node.name in NAVIGATION or node.get('role') in ('navigation', 'menubar', 'menu'))
    if not declared and not in_navigation:
        return set()
    controlled = soup.find(id=opener['aria-controls']) if opener.get('aria-controls') else None
    for panel in (controlled, opener.find_parent('li'), *opener.find_next_siblings(limit=2)):
        found = {_address(link['href'], base) for link in panel.select('a[href]')} - {None} if panel is not None else set()
        if len(found) >= 2:  # one link next to an icon is not a menu
            return found
    return set()


def menus_as_links(unreached, original_document, base, reached_destinations):
    """Lost openers whose menu is no longer needed: every address in it is a Tab stop of the candidate.

    A page was rejected for the buttons that open its menus although their
    destinations were direct links (samsung.com/mx). All the addresses are required, compared with
    the ones Tab reached, not with links merely present. Carousel arrows and tabs open no menu."""
    from bs4 import BeautifulSoup
    available = {_address(value) for value in reached_destinations or []} - {None}
    if not available or not original_document:
        return []
    soup, openers = BeautifulSoup(original_document, 'html.parser'), {}
    for node in soup.find_all(True):
        if node.name not in ('button', 'summary', 'a', 'input') and node.get('tabindex') is None and node.get('role') != 'button':
            continue
        image = node.find('img')
        for name in (node.get('aria-label'), node.get_text(' ', strip=True), node.get('title'), node.get('alt'), image and image.get('alt')):
            name = ' '.join(str(name or '').split()).casefold()[:160]
            if name:
                openers.setdefault((node.name.upper(), name), []).append(node)
    replaced = []
    for key in unreached:
        nodes = openers.get((str(key).split('|', 1)[0].upper(), _name(key)), [])
        menus = [found for found in (_menu_addresses(node, soup, base) for node in nodes) if found]
        if menus and all(found <= available for found in menus):
            replaced.append(key)
    return replaced


def evaluate(original_transports, candidate_transport, original_check=None, candidate_check=None, original_document=None, base=None):
    originals = [t for t in original_transports if t]
    if not originals or not candidate_transport:
        return {'version': VERSION, 'status': 'review_required', 'reasons': ['missing_replay_evidence'], 'details': {}}
    reasons, details = [], {}
    candidate = _visible(candidate_transport)
    for metric, reason in (('broken_images', 'broken_images_introduced'), ('broken_media', 'broken_media_introduced')):
        before = max(_visible(t).get(metric, 0) for t in originals)
        if candidate.get(metric, 0) > before:
            reasons.append(reason)
            details[metric] = {'original': before, 'candidate': candidate.get(metric, 0)}
    if original_check is not None and candidate_check is not None:
        if 'blank_candidate' in candidate_check.get('reasons', []) and 'blank_candidate' not in original_check.get('reasons', []):
            reasons.append('blank_candidate')
        for metric, reason in (('unresolved_local_targets', 'unresolved_control_target_introduced'),
                               ('invalid_destinations', 'invalid_destination_introduced')):
            key = lambda item: json.dumps(item, sort_keys=True)
            before = {key(item) for item in (original_check.get('metrics') or {}).get(metric) or []}
            new = [item for item in (candidate_check.get('metrics') or {}).get(metric) or [] if key(item) not in before]
            if new:
                reasons.append(reason)
                details[metric] = new[:5]
    painted = rendered_content.evaluate(originals, candidate_transport)
    if painted:
        details['rendered_content'] = painted
        if painted['status'] == 'rejected':
            reasons.append('rendered_content_lost')
    known = set().union(*(script_errors(t) for t in originals))
    families = {_family(message) for message in known}
    new_errors = sorted(m for m in script_errors(candidate_transport) if _family(m) not in families)
    if new_errors:
        reasons.append('script_errors_introduced')
        details['script_errors'] = new_errors[:5]
    after = _keyboard(candidate_transport)
    # Versions name stops differently (v3 by label, v1-v2 by value): only the same version compares.
    before = [k for k in map(_keyboard, originals) if k and after and k.get('version') == after.get('version')]
    if after and not before and any(map(_keyboard, originals)):
        details['keyboard'] = 'not_comparable: the original was traversed by another version'
    elif after and before:
        reference = max(before, key=lambda k: k.get('reached_count', 0))
        required = distinct_stops(reference.get('reached', []), reference.get('destinations'), reference.get('nested'))
        unreached = keyboard_unreached(required, after.get('reached', []))
        replaced = menus_as_links(unreached, original_document, base, after.get('destinations')) if unreached else []
        for key in replaced:
            unreached.remove(key)
        coverage = 1 - len(unreached) / max(len(required), 1)
        details['keyboard'] = {'original_stops': reference.get('reached_count', 0), 'original_distinct_stops': len(required),
                               'original_completed': reference.get('completed'), 'candidate_completed': after.get('completed'),
                               'candidate_stops': after.get('reached_count', 0),
                               'coverage': round(coverage, 3), 'candidate_trap': after.get('trap')}
        if replaced:
            details['keyboard']['menus_as_links'] = replaced[:200]
        # bookingcenter.com: Tab enters a cycle in the original itself, and each traversal stops at
        # another point of the page; two truncated lists do not show that a control was lost.
        truncated = not after.get('completed') and not any(k.get('completed') for k in before)
        # The candidate used every press before the end and had already reached as many stops as the
        # original: stops it added pushed the rest past the limit, which does not show they were lost.
        limit = after.get('limit') or 0
        exhausted = (not after.get('completed') and limit > 0 and (after.get('presses') or 0) >= limit
                     and after.get('reached_count', 0) >= reference.get('reached_count', 0))
        if truncated and any(k.get('trap') for k in before):
            details['keyboard']['reach'] = 'not_comparable: the original never completes its own traversal'
        elif exhausted:
            details['keyboard']['reach'] = 'not_comparable: the candidate reached the press limit after more stops than the original'
        elif len(required) >= THRESHOLDS['keyboard_minimum_original_stops'] and coverage < THRESHOLDS['keyboard_reach_coverage']:
            reasons.append('keyboard_reach_loss')
            # The whole list (bounded) lets the next attempt restore what it lost.
            details['keyboard']['unreached'] = unreached[:200]
        if after.get('trap') and not any(k.get('trap') for k in before):
            reasons.append('keyboard_trap_introduced')
    elif not after:
        details['keyboard'] = 'not_observed'
    return {'version': VERSION, 'status': 'rejected' if reasons else 'admitted', 'reasons': reasons, 'details': details,
            'thresholds': THRESHOLDS,
            'scope': 'Defects introduced relative to every replay of the original in the same frozen environment: '
                     'broken resources, blank page, local control targets, destinations, content no longer painted, uncaught script errors and '
                     'sequential keyboard reach. Activation, backend tasks and remote destinations are not certified.'}


def feedback(result):
    """Repair guidance for a rejected candidate."""
    if not result or not result.get('reasons'):
        return ''
    return ('\nRejected proposal broke page functionality that the original had (' + ', '.join(result['reasons']) +
            '). Keep existing ids, classes and elements that scripts and controls depend on, keep every control reachable '
            'with Tab in the same order and do not trap focus:\n' + json.dumps(result.get('details', {}), ensure_ascii=False)[:3000]
            + rendered_content.advice((result.get('details') or {}).get('rendered_content')))
