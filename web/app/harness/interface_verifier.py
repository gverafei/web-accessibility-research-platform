"""Category-aware interface verification of recorded pages.

The contracts, rules and questions are in interface_protocol.json:

1. category contract: acquired (capture vs. local replay), patched (P1-P3
   candidates) or generated (P4/P5 regeneration);
2. complete recorded coverage: every 1920 x 1080 segment of both pages, in
   windows of two views per role;
3. five typed judgments per window (content fidelity/adequacy, presentation,
   controls, evidence coherence, semantic adequacy), each meets /
   material_defect / insufficient;
4. one evidence-recovery round when a window is insufficient;
5. a defect is confirmed with one neighbouring view on each side before it
   rejects the window;
6. the page is rejected when any window is rejected; for generated pages whose
   only defect is presentation, a final practical-impact question decides.

Harness addition (v4, attribution): for patched/generated candidates a confirmed
defect is judged again with the original page's own local replay as REFERENCE.
If the candidate meets the contract against that replay, the difference comes
from the replay instrument (e.g. scroll-triggered animations the local
reproducer does not run) and not from the remediation, so it does not veto.
"""
import base64
import json
import re
from pathlib import Path

from .parallel_calls import ordered

from .contracts import ContractError, canonical

VERSION = 'interface-verification-v4'
PROTOCOL = json.loads((Path(__file__).with_name('interface_protocol.json')).read_text())
DIMENSIONS = tuple(PROTOCOL['dimensions'])
# In the calibration of the method the acquired reference was the live page, so a
# broken copy appeared as a mismatch. In the harness the reference is the acquisition
# itself (a frozen source file or the captured browser state): when it is already blank,
# blocked or unstyled, the replay matches it and every comparative question is met. This
# absolute question restores the requirement that matching unusable pages do not pass.
SOURCE_VALIDITY = (
    'SOURCE VALIDITY (absolute, not comparative). Judge the REFERENCE views on their own, ignoring '
    'whether the target matches them. Do they show a meaningful, styled rendering of the site main '
    'purpose that could serve as the source of an accessibility experiment? Choose material_defect when '
    'the reference itself is blank or reduced to header/footer with the main content missing; an access '
    'block, bot challenge, publisher error or wall that replaces the page; or substantially unstyled, '
    'with default browser styling such as stacked bullet lists of navigation, raw oversized icons or logos '
    'and no page layout, even when the target reproduces it exactly. A sparse but styled page, a login or '
    'landing page whose purpose is visible, dark themes, consent banners, advertising, an animation or '
    'video frame and lazy placeholders in an otherwise styled page are not defects. Use insufficient only '
    'when this window shows too little of the page to judge. This window holds the start of the page.')


def dimensions(category, index=0):
    # Asked only in the window holding the start of the page: blank, blocked and unstyled
    # acquisitions show there, while later windows (footers, unloaded ads) would read as
    # 'main content missing'.
    return DIMENSIONS + (('source_validity',) if category == 'acquired' and index == 0 else ())
WINDOW = PROTOCOL['window_size_per_role']
NEIGHBOURS = PROTOCOL['context_neighbors_per_side']
CRITERIA = {
    'meets': 'Core interface meets this dimension under the category contract and contextual materiality policy.',
    'material_defect': 'An observable material defect in core information or essential controls violates this dimension after applying contextual exclusions.',
    'insufficient': 'Evidence is genuinely insufficient to assess essential interface requirements, not simply different or missing an optional region.',
}
RECOVERY = {
    'round': 1, 'maximum_rounds': 1,
    'instruction': ('Evidence files and available DOM context have been checked. Make a final '
                    'judgment of the observed requirements only. Use meets when the observed '
                    'interface satisfies them; use material_defect for an observable material '
                    'violation. Missing optional widgets, differences allowed by the category, '
                    'untested interactions and unseen reference regions are not material '
                    'violations. Do not invent a defect to express uncertainty.'),
}
SCOPE = ('One bounded visual window from complete recorded page coverage. All windows will be evaluated '
         'and their material defects aggregated. Interpret regions under the category contract and '
         'contextual materiality policy.')
DECISION_SCOPE = ('The decision concerns the observed interface under the declared category. Do not require '
                  'unobserved interactions, unavailable reference coverage or factual fact-checking. A blocked '
                  'or blank target visible in the screenshots is assessable as a material defect, not absent evidence.')
WINDOW_INSTRUCTION = ('Assess only the visible regions in this window. Other windows cover the rest of both pages. '
                      'Scroll positions locate evidence and do not demand equal layouts. A page ending earlier or a '
                      'region outside this window is not itself content loss. For regenerated pages the reference '
                      'establishes purpose, not a copied content inventory. Use component context and the stated '
                      'dynamic/advertising exclusions. Do not infer interaction failures.')
REGION_ROLES = ('Before deciding whether a visual difference is a defect, identify its role. Distinguish the actual '
                'web-page interface from an interface depicted INSIDE an illustration, device mockup, screenshot, video, '
                'canvas or product demonstration. Text/advertising shown inside an animated example screen may change or '
                'disappear between frames; this is not loss of the actual page\'s information when its surrounding '
                'explanation, product meaning and real controls remain intact. Likewise allow changing advertising '
                'creatives and coherent carousel slides. This does not excuse missing actual page headings, descriptive '
                'text, editorial/product imagery, or essential real action labels. An animated background does not make '
                'overlaid actual-page text optional. Judge the role from the screenshots together with the saved '
                'component context; do not classify every empty region or broken editorial image as an animation.')
# The method evaluated complete coverage of at most 16 views per role (16,000 CSS px);
# longer pages are judged on that span, and deterministic replay checks cover the rest.
MAX_VIEWS = 16
COMPONENT = re.compile(r'carousel|slider|swiper|slick|marquee|lottie|animat|ticker|banner|modal|cookie|consent', re.I)
ATTRIBUTES = ('id', 'class', 'style', 'src', 'aria-label', 'title', 'aria-roledescription')


def dom_context(html, role, artifact_role='rendered', components=40, rules=15):
    """Factual component inventory of a saved DOM (animation, carousel, embeds, fixed/sticky)."""
    import hashlib
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html, 'html.parser')
    found = []
    for element in soup.find_all(True):
        tag = element.name
        label = ' '.join(element.get('class', [])) + ' ' + str(element.get('id', ''))
        style = str(element.get('style', ''))
        if (tag in ('iframe', 'nav', 'header', 'video', 'canvas', 'embed', 'object') or '-' in tag
                or element.get('aria-roledescription') or COMPONENT.search(label)
                or re.search(r'position\s*:\s*(fixed|sticky)', style)):
            item = {'tag': tag}
            for key in ATTRIBUTES:
                value = element.get(key)
                if value:
                    value = ' '.join(value) if isinstance(value, list) else str(value)
                    item[key] = value[:300]
            found.append(item)
            if len(found) >= components:
                break
    css = []
    for block in soup.find_all('style'):
        for selector, body in re.findall(r'([^{}]+)\{([^{}]*position\s*:\s*(?:fixed|sticky)[^{}]*)\}', block.get_text() or ''):
            css.append({'selector': selector.strip()[:200], 'declarations': body.strip()[:400]})
            if len(css) >= rules:
                break
        if len(css) >= rules:
            break
    return {'role': role, 'artifact_role': artifact_role,
            'sha256': hashlib.sha256(html.encode('utf-8', 'surrogateescape')).hexdigest(),
            'components': found, 'fixed_or_sticky_rules': css,
            'component_count': len(found), 'rule_count': len(css)}


def _viewport(record):
    """Screen size the record was measured at (selectable per acquisition); 1920x1080 otherwise."""
    data = record['data']
    for value in (data.get('viewport'), (data.get('environment') or {}).get('viewport')):
        if isinstance(value, dict) and value.get('width') and value.get('height'):
            return int(value['width']), int(value['height'])
    return VIEWPORT


def recorded_views(store, capture, audit):
    """Complete segment coverage of both pages; the single screenshot is the fallback."""
    reference = (capture['data'].get('screenshot_segments') or {}).get('segments') or []
    if not reference and capture['data'].get('screenshot_id'):
        width, height = _viewport(capture)
        reference = [{'artifact_id': capture['data']['screenshot_id'], 'x': 0, 'y': 0, 'width': width, 'height': height}]
    target = []
    manifest = audit['data'].get('artifacts', {}).get('segments')
    if manifest:
        target = json.loads(store.read_blob(manifest)).get('segments', [])
    if not target and audit['data'].get('artifacts', {}).get('screenshot'):
        width, height = _viewport(audit)
        target = [{'artifact_id': audit['data']['artifacts']['screenshot'], 'x': 0, 'y': 0, 'width': width, 'height': height}]
    return reference[:MAX_VIEWS], target[:MAX_VIEWS]


def _image(store, view):
    media = store.get(view['artifact_id'])['data'].get('media_type', 'image/jpeg')
    return {'type': 'image_url', 'image_url': {'url': 'data:' + media + ';base64,' +
                                              base64.b64encode(store.read_blob(view['artifact_id'])).decode()}}


def _views(reference, target, first, last):
    """Interleave reference/target views of the same index (aligned by recorded order)."""
    chosen = []
    for index in range(max(first, 0), last):
        for role, views in (('reference', reference), ('target', target)):
            if index < len(views):
                chosen.append((role, views[index]))
    return chosen


def _questions(category, recovery=False, index=0):
    allowed = {k: v for k, v in CRITERIA.items() if not (recovery and k == 'insufficient')}
    texts = dict(PROTOCOL['questions'], source_validity=SOURCE_VALIDITY)
    return [{'type': 'choice', 'name': name, 'instructions': texts[name],
             'choices': [{'value': k, 'description': v} for k, v in allowed.items()]} for name in dimensions(category, index)]


VIEWPORT = (1920, 1080)  # evaluator/desktop_profile.js default; see _viewport
TRANSIENT_RETRIES = 2
TRANSIENT_STATUS = re.compile(r'Provider returned HTTP (408|429|5\d\d)\b')


def _transient(error):
    return bool(TRANSIENT_STATUS.search(str(error)))


def _judge(answers, category, recovery=False, index=0):
    names = dimensions(category, index)
    if any(item.get('type') == 'refusal' for item in answers.values()) or set(answers) != set(names):
        raise ContractError('Interface verification refused or incomplete')
    choices = {name: answers[name]['choice'] for name in names}
    if not recovery and 'insufficient' in choices.values():
        return choices, None
    return choices, 'rejected' if 'material_defect' in choices.values() else 'admitted'


def _probability(answer, value):
    for item in answer.get('probabilities') or []:
        if item.get('value') == value:
            return item.get('probability')
    return None


ATTRIBUTION = ('The REFERENCE images in this request are the ORIGINAL page replayed locally with the same '
               'instrument as the TARGET, not the live acquisition. Judge only differences the remediation '
               'introduced relative to this replay; content or presentation that is equally absent in both '
               'comes from the replay instrument and meets the contract.')


def verify_interface(store, providers, run, ident, capture, audit, category, model, *, rendered_reference=None,
                     original_audit=None):
    """Return the page decision with window-level evidence."""
    if category not in PROTOCOL['contracts']:
        raise ContractError('Unknown interface verification category')
    reference, target = recorded_views(store, capture, audit)
    replay = []
    if original_audit is not None and category in ('patched', 'generated'):
        replay = recorded_views(store, capture, original_audit)[1]
    if not reference or not target:
        return {'version': VERSION, 'category': category, 'status': 'review_required',
                'rationale': 'Recorded screenshot coverage is incomplete.', 'windows': [], 'calls': 0}
    context_dom = []
    for role, artifact in (('reference', rendered_reference or capture['data'].get('rendered_id')),
                           ('target', audit['data'].get('artifacts', {}).get('rendered'))):
        if artifact:
            try:
                context_dom.append(dom_context(store.read_blob(artifact).decode('utf-8', 'replace'), role))
            except (KeyError, OSError, ValueError):
                pass
    policy = PROTOCOL['contextual_policy']
    contract = PROTOCOL['contracts'][category]
    if category == 'generated':
        contract += ' ' + PROTOCOL['regenerated_requirements']
    total = max(len(reference), len(target))
    asked = []

    def ask(views, index, context=False, recovery=False, visual=False, attribution=False):
        state = {'contract': contract + (' ' + ATTRIBUTION if attribution else ''),
                 'image_order': [{'index': i + 1, 'role': role, 'x': view.get('x', 0), 'y': view.get('y', 0),
                                  'width': view.get('width'), 'height': view.get('height')}
                                 for i, (role, view) in enumerate(views)],
                 'coverage': {'reference': bool(reference), 'target': bool(target)},
                 'scope': SCOPE, 'contextual_materiality_policy': policy, 'saved_dom_context': context_dom,
                 'coverage_validation': {'complete': bool((capture['data'].get('screenshot_segments') or {}).get('complete', True)),
                                         'reference_role': 'purpose' if category == 'generated' else 'fidelity',
                                         'binding': 'Each image set belongs to the recorded capture and audit of this harness run.'},
                 'decision_scope': DECISION_SCOPE,
                 'observation_window': dict({'index': index + 1, 'total': (total + WINDOW - 1) // WINDOW,
                                             'full_case_reference_views': len(reference),
                                             'full_case_target_views': len(target),
                                             'instruction': WINDOW_INSTRUCTION},
                                            **({'context_overlap_views_per_side': NEIGHBOURS} if context else {})),
                 'region_role_interpretation': REGION_ROLES}
        if recovery:
            state['evidence_recovery'] = RECOVERY
        labels = ['Image %d: %s, viewport origin x=%s, y=%s, %s x %s pixels.' % (
            i + 1, role.upper(), view.get('x', 0), view.get('y', 0), view.get('width'), view.get('height'))
            for i, (role, view) in enumerate(views)]
        if visual:
            questions = [{'type': 'choice', 'name': 'visual_impact', 'instructions': PROTOCOL['presentation_impact_question'],
                          'choices': [{'value': 'non_material', 'description': 'Essential information remains understandable and essential visible controls usable.'},
                                      {'value': 'material', 'description': 'Presentation makes essential information unintelligible or essential visible controls unusable.'}]}]
        else:
            questions = _questions(category, recovery, index)
        stage = ('impact' if visual else 'attribution' if attribution else 'context' if context else 'assessment') + ('-recovery' if recovery else '')
        expected = {q['name'] for q in questions}
        images = [_image(store, view) for _, view in views]
        # A transient provider failure (HTTP 408/429/5xx) or an
        # incomplete/refused answer is not evidence about the page. Ask again under a
        # new logical key (a failed key is checkpointed and never replayed), at most
        # TRANSIENT_RETRIES times; the final failure still propagates unchanged.
        for attempt in range(TRANSIENT_RETRIES + 1):
            key = '%s:w%d:%s' % (ident, index + 1, stage) + ('' if attempt == 0 else ':retry%d' % attempt)
            asked.append(key)
            try:
                answers = providers.decisions(run, 'review', key, canonical(state), questions,
                                              model=model, image_parts=images, image_labels=labels)
            except ContractError as error:
                if attempt < TRANSIENT_RETRIES and _transient(error):
                    continue
                raise
            if attempt < TRANSIENT_RETRIES and (set(answers) != expected or
                                                any(item.get('type') == 'refusal' for item in answers.values())):
                continue
            return answers

    def judge_window(index):
        first = index * WINDOW
        own = _views(reference, target, first, first + WINDOW)
        record = {'index': index + 1, 'views': len(own)}
        choices, decision = _judge(ask(own, index), category, index=index)
        if decision is None:
            choices, decision = _judge(ask(own, index, recovery=True), category, recovery=True, index=index)
            record['recovered'] = True
        if decision == 'rejected':
            record['assessment'] = choices
            near = _views(reference, target, first - NEIGHBOURS, first + WINDOW + NEIGHBOURS)
            answers = ask(near, index, context=True)
            choices, decision = _judge(answers, category, index=index)
            if decision is None:
                answers = ask(near, index, context=True, recovery=True)
                choices, decision = _judge(answers, category, recovery=True, index=index)
            record['confirmation'] = choices
            record['blocking_confidence'] = max([_probability(answers[name], 'material_defect') or 0
                                                 for name, value in choices.items() if value == 'material_defect'] or [0])
            if decision == 'rejected' and replay:
                near = _views(replay, target, first - NEIGHBOURS, first + WINDOW + NEIGHBOURS)
                answers = ask(near, index, context=True, attribution=True)
                attributed, verdict = _judge(answers, category, index=index)
                if verdict is None:
                    attributed, verdict = _judge(ask(near, index, context=True, recovery=True, attribution=True),
                                                 category, recovery=True, index=index)
                record['attribution'] = attributed
                if verdict == 'admitted':
                    record['instrument_difference'] = choices
                    decision, choices = 'admitted', attributed
                    record.pop('blocking_confidence', None)
        record['decision'] = decision
        record['choices'] = choices
        return record
    windows = list(ordered(judge_window, range((total + WINDOW - 1) // WINDOW)))
    defects = sorted({name for w in windows if w['decision'] == 'rejected'
                      for name, value in w['choices'].items() if value == 'material_defect'})
    status = 'rejected' if any(w['decision'] == 'rejected' for w in windows) else 'admitted'
    impact = None
    if status == 'rejected' and category == 'generated' and defects == ['presentation']:
        impact = 'non_material'
        for w in windows:
            if w['decision'] != 'rejected':
                continue
            first = (w['index'] - 1) * WINDOW
            near = _views(reference, target, first - NEIGHBOURS, first + WINDOW + NEIGHBOURS)
            answer = ask(near, w['index'] - 1, context=True, visual=True)['visual_impact']
            w['presentation_impact'] = answer['choice']
            if answer['choice'] == 'material':
                impact = 'material'
                break
        status = 'rejected' if impact == 'material' else 'admitted'
    confidence = max([w.get('blocking_confidence', 0) for w in windows] or [0])
    rationale = ('Material defects confirmed in ' + ', '.join(defects) + ' (' + ', '.join(
        str(w['index']) for w in windows if w['decision'] == 'rejected') + ' of ' + str(len(windows)) + ' windows).'
                 if status == 'rejected' else
                 'All ' + str(len(windows)) + ' observation windows meet the ' + category + ' contract.')
    return {'version': VERSION, 'category': category, 'status': status, 'rationale': rationale,
            'defective_dimensions': defects if status == 'rejected' else [], 'presentation_impact': impact,
            'blocking_confidence': confidence if status == 'rejected' else 0.0,
            'windows': windows, 'calls': len(asked), 'reference_views': len(reference), 'target_views': len(target),
            'replay_views': len(replay),
            'instrument_windows': [w['index'] for w in windows if 'instrument_difference' in w]}
