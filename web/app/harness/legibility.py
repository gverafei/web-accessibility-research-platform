"""Loss of legibility caused by a color repair.

The evaluator (evaluator/text_legibility.js) measures recolored text against the pixels painted
behind it. A repair that leaves a text below its contrast requirement, and worse than before, is a
regression even when the Axe or IBM counts improve (hostinger.com #160).
"""
import json


def losses(audit):
    """Texts that the added styles made less legible, from an audit's data."""
    measured = (((audit or {}).get('replay') or {}).get('diagnostics') or {}).get('text_legibility') or {}
    return [item for item in measured.get('worse') or [] if isinstance(item, dict)]


def regression(audit):
    """The entry for ``improvement['regressions']``, or None."""
    found = losses(audit)
    return {'metric': 'Text legibility', 'before': 0, 'after': len(found)} if found else None


def feedback(audit, limit=6):
    """Prompt text for the next proposal, or an empty string."""
    found = losses(audit)
    if not found:
        return ''
    return ('\nThe rejected proposal made these texts less legible. Contrast was measured on the rendered pixels, '
            'including gradients and images that the checkers ignore. If a finding names the text and "before" '
            'already meets "required", that finding is a false positive: leave the text unchanged. If no finding '
            'names it, your selector was too broad: narrow it so that it matches only the failing elements. '
            'Repeat the other repairs of the rejected proposal.' + _wrong_direction(found) + _scrolled(found) + '\n'
            + json.dumps(found[:limit], ensure_ascii=False))


def _wrong_direction(found):
    """Advice for texts that did fail and were repaired toward their background (adspower.net: white
    on a pulsing blue label became navy in two of five proposals, with Axe 1 and IBM 2 lost)."""
    if not any(item['before']['contrast'] < item['required'] for item in found if not item.get('scrolled')):
        return ''
    return (' Where "before" is also below "required", the text does need a repair but your color went the wrong '
            'way, closer to its "background": keep the original color or go further from the background, or change '
            'the background. If "faded" is true, the element or an ancestor is translucent, often while it '
            'animates, and that is what lowers the contrast: set opacity: 1 and animation: none on that element, '
            'and leave its color.')


def _scrolled(found):
    """Advice for a fixed header that changes when the page scrolls (docker.com: white menu text, sound
    over the dark hero, became white on white below it)."""
    if not any(item.get('scrolled') for item in found):
        return ''
    return (' Items with "scrolled": true were measured after scrolling the page, when its fixed or sticky container '
            'changes its background: your color is not legible in that state. Both states must be legible. "states" '
            'gives the opening tags at the top and after scrolling: write a selector that applies your color only in '
            'the state that needs it, or set the text color and the background of the container together.')


def remember(memory, audit):
    """Keep the texts that a repair made illegible for the rest of the run.

    The feedback above lasts one iteration: dcentwallet.com darkened the same banner in five of
    eleven proposals, and their sound repairs (Axe 0, Lighthouse 100) were lost each time. seedsavers.org painted the same dark green
    on dark green in four of six."""
    known = {(item['html'], item['text']) for item in memory}
    for item in losses(audit):
        if (item['html'], item['text']) not in known:
            known.add((item['html'], item['text']))
            memory.append(item)
    return memory


def reminder(memory, limit=12):
    """Prompt text for every later proposal, or an empty string."""
    rest = [item for item in memory if not item.get('scrolled')]
    sound = [item for item in rest if item['before']['contrast'] >= item['required']][:limit]
    weak = [item for item in rest if item['before']['contrast'] < item['required']][:limit]
    moving = [item for item in memory if item.get('scrolled')][:limit]
    text = ''
    if sound:
        text += ('\nDo not change the color or background of these texts, even if a finding names them: earlier '
                 'proposals were rejected for it. On the rendered pixels they already meet the requirement.\n'
                 + json.dumps([{key: item[key] for key in ('html', 'text')} for item in sound], ensure_ascii=False))
    if weak:
        text += ('\nThese texts need more contrast, but earlier proposals were rejected because their color came '
                 'closer to the background. Each one is listed with the background measured behind it and the color '
                 'that failed: on a dark background use a lighter color, on a light background a darker one, with a '
                 'selector that reaches only that text.\n'
                 + json.dumps([{'html': item['html'], 'text': item['text'], 'background': item.get('background'),
                                'failed_color': item['after'].get('color'), 'required': item['required']}
                               for item in weak], ensure_ascii=False))
    if moving:
        text += ('\nThese texts are in a fixed or sticky container that changes when the page scrolls, and earlier '
                 'proposals left them illegible in that state. A new color must be legible at the top and after '
                 'scrolling: limit it to one state with the difference shown in "states", or set the text color and '
                 'the background of the container together.\n'
                 + json.dumps([{key: item.get(key) for key in ('html', 'text', 'background', 'states')}
                               | {'failed_color': item['after'].get('color'), 'required': item['required']}
                               for item in moving], ensure_ascii=False))
    return text
