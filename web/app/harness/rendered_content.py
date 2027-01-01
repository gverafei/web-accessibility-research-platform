"""Content that a candidate keeps in its document but no longer paints as the original did.

The evaluator (evaluator/rendered_content.js) records every text, image and icon with its visibility,
opacity and scale. Content that is absent from the candidate's document is not judged here: that is
the content retention check. This one covers what the document cannot show (sat.services #247: half-size
sections, transparent icons and a missing section, with all texts, links and images in place), and text
that a picture the size of an icon now covers (minhngoc.net.vn #285 and #356: links made inline-block put
each row's status icon on its name).
"""
VERSION = 'rendered-content-regression-v3'
MIN_SCALE = 0.8     # of the original scale
MIN_OPACITY = 0.5   # of the original opacity
# A rejection needs three items, or a twentieth of the painted text. Of the 125 retained pages (20 Dec 2026)
# one had a single item, a rotating banner; the damage reproduced on sat.services has nine.
MIN_ITEMS = 3
MIN_TEXT_SHARE = 0.05
# A text is covered when a picture paints over a fifth of it; the same picture may not cover a twentieth
# of it in any replay of the original (the evaluator records nothing below that). In minhngoc.net.vn
# #356 five names were covered by 28 % to 45 %; its original has no covered text.
MIN_COVERED = 0.2


def _items(transport):
    record = (transport or {}).get('rendered_content') or {}
    if record.get('status') != 'completed':
        return None
    return {(item['kind'], item['key']): item for item in record.get('items') or []}


def _losses(originals, candidate):
    """Items painted in every replay of the original and hidden, shrunken or faded in the candidate."""
    replays = [items for items in map(_items, originals) if items is not None]
    after = _items(candidate)
    if not replays or after is None:
        return None, 0, 0
    found = []
    for key, first in replays[0].items():
        before = [items.get(key) for items in replays]
        # What one replay of the original does not paint (a slide, a timed banner) is not stable content.
        if key not in after or not all(item and item['visible'] for item in before):
            continue
        item = after[key]
        scale, opacity = min(i['scale'] for i in before), min(i['opacity'] for i in before)
        change = ('hidden' if not item['visible'] else 'shrunken' if item['scale'] < MIN_SCALE * scale
                  else 'faded' if item['opacity'] < MIN_OPACITY * opacity else None)
        if change:
            found.append({'kind': first['kind'], 'content': first['key'], 'size': first['size'], 'change': change,
                          'before': {'scale': scale, 'opacity': opacity},
                          'after': {'scale': item['scale'], 'opacity': item['opacity']}})
    # A rotating banner shows another of its messages (ahrefs.com): what was hidden in every replay
    # of the original and is painted now stands for what it replaced.
    revealed = sum(bool(item['visible'] and key in replays[0] and not any(items.get(key, {}).get('visible') for items in replays))
                   for key, item in after.items())
    painted = sum(item['size'] for item in replays[0].values() if item['kind'] == 'text' and item['visible'])
    return found, revealed, painted


def _covered(originals, candidate):
    """Texts that a picture covers in the candidate and in no replay of the original.

    A picture counts only for the texts it covers beyond the most it covers in any replay of the
    original: a link text rewritten under its own decorative background is the same covering with
    another key, not a new one. Pictures an evaluator could not measure on either side are left out,
    and nothing is judged when either list was cut short (review of 21 Dec 2026)."""
    records = [(t or {}).get('rendered_content') or {} for t in originals]
    after = (candidate or {}).get('rendered_content') or {}
    # Evidence recorded before this observation existed, or by another version of it, is judged as before.
    if ('covered' not in after or not all('covered' in record for record in records)
            or any(record.get('version') != after.get('version') for record in records)
            or any(record.get('covered_truncated') for record in records + [after])):
        return []
    unknown = {name for record in records + [after] for name in record.get('unmeasured') or []}
    before = {(c['text'], c['picture']) for record in records for c in record['covered']}
    most = {}
    for record in records:
        counts = {}
        for c in record['covered']:
            counts[c['picture']] = counts.get(c['picture'], 0) + 1
        for picture, count in counts.items():
            most[picture] = max(most.get(picture, 0), count)
    sizes = {item['key']: item['size'] for item in after.get('items') or [] if item['kind'] == 'text'}
    found = []
    for picture in sorted({c['picture'] for c in after['covered']} - unknown):
        new = sorted((c for c in after['covered'] if c['picture'] == picture and c['share'] >= MIN_COVERED
                      and (c['text'], picture) not in before), key=lambda c: -c['share'])
        excess = sum(1 for c in after['covered'] if c['picture'] == picture) - most.get(picture, 0)
        found += [{'kind': 'text', 'content': c['text'], 'size': sizes.get(c['text'], len(c['text'])), 'change': 'covered',
                   'picture': picture, 'after': {'covered': c['share']}} for c in new[:max(0, excess)]]
    return found


def evaluate(originals, candidate):
    """Comparison for the functional evidence, or None when either side lacks the observation."""
    found, revealed, painted = _losses(originals, candidate)
    if found is None:
        return None
    found += _covered(originals, candidate)
    hidden = [item for item in found if item['change'] == 'hidden']
    reduced = [item for item in found if item['change'] != 'hidden']  # shrunken, faded or covered
    lost = len(reduced) + max(0, len(hidden) - revealed)
    share = sum(item['size'] for item in found if item['kind'] == 'text') / painted if painted else 0
    material = lost >= MIN_ITEMS or (lost > 0 and share >= MIN_TEXT_SHARE)
    return {'version': VERSION, 'status': 'rejected' if material else 'admitted', 'lost': lost, 'revealed': revealed,
            'text_share': round(share, 3), 'items': found[:40]}


def advice(result):
    """Repair guidance; the items themselves go in the details of the functional feedback."""
    if not result or result.get('status') != 'rejected':
        return ''
    return ('\nThe proposal keeps this content in the document but does not paint it as the original does: '
            '"hidden" is transparent, invisible or without size, "shrunken" has a smaller scale and "faded" a lower '
            'opacity. The usual cause is a rule on animation, transition, transform, opacity or visibility whose '
            'selector also reaches elements that a script or an animation reveals. Remove those declarations, or limit '
            'them to the elements of the finding, and keep the other repairs.'
            + ('\n"covered" text now lies under an image, an SVG or a background image that did not cover it in the '
               'original. The usual cause is a change of display, width, padding or float on its element or a parent: '
               'making a link inline-block shrinks the blocks inside it, and a background drawn at their edge lands on '
               'the text. Drop that change for these elements, or keep room for the picture beside the text.'
               if any(item['change'] == 'covered' for item in result.get('items') or []) else ''))
