"""One selection policy for refinement rollback and final publication.

This is a lexicographic engineering objective, not a global improvement score
or additional acceptance threshold. Born designs are not rewarded for copying
the original screenshot.
"""
import math
import json


POLICY='automated targets, protected content, Axe/Lighthouse, then visual tie-break for repair steps 1-3'
OUTCOME_POLICY='any observed improvement from original, candidate usability and visual admission; rank eligible candidates by targets/Axe/Lighthouse, then fidelity as tie-break'
IMPROVEMENT_VERSION='observed-improvement-without-audit-regression-v3'


def improvement_evidence(original_axe, original_lighthouse, axe, lighthouse, taxonomy=None, original_ibm=None, ibm=None):
    """Observed improvement in any metric; targets and fidelity are not vetoes.

    A candidate that is worse than the original on Axe,
    Lighthouse or IBM Equal Access violations is reported under ``regressions``;
    admission rejects it, so a gain on one tool can no longer hide a loss on
    another. IBM counts violations, not the rounded status, so one new failure
    is not hidden."""
    gains=[];regressions=[]
    for label,before,after,direction in [('Axe',original_axe,axe,-1),('Lighthouse',original_lighthouse,lighthouse,1),('IBM',original_ibm,ibm,-1)]:
        if type(before)in(int,float) and type(after)in(int,float) and math.isfinite(before)and math.isfinite(after):
            if direction*(after-before)>0:
                gains.append({'metric':label,'before':before,'after':after})
            elif direction*(after-before)<0:
                regressions.append({'metric':label,'before':before,'after':after})
        elif label=='IBM' and type(before)in(int,float) and math.isfinite(before) and after is None:
            # purplant.es #273: IBM was skipped for lack of time and the candidate was delivered unchecked.
            regressions.append({'metric':label,'before':before,'after':'not measured'})
    if isinstance(taxonomy,dict)and taxonomy.get('status')=='completed':
        before=taxonomy.get('original',{}).get('categories',{});after=taxonomy.get('retained',{}).get('categories',{})
        for category in ['Syntactic','Semantic','Layout']:
            a=before.get(category,{});b=after.get(category,{})
            if a.get('judged',0)>0 and b.get('judged',0)>0 and type(a.get('failed'))is int and type(b.get('failed'))is int and b['failed']<a['failed'] and b.get('unassessed',0)<=a.get('unassessed',0):
                gains.append({'metric':category,'before':a['failed'],'after':b['failed'],
                              'scope':'Observed failure counts with no increased unassessed count; changed/removed opportunities reported separately, not certified repairs.'})
    return {'version':IMPROVEMENT_VERSION,'improved':bool(gains),'gains':gains,'regressions':regressions,
            'non_regressive':not regressions}


def admitted_improvement(assessment_status, rank, incumbent_rank, *, zero_shot=False, improvement=None, incumbent_original=False):
    """Zero-shot records its one output; harness delivery requires admission."""
    if zero_shot:
        return True
    if improvement is not None:
        if improvement.get('regressions'):
            return False  # Never deliver a candidate worse than the original.
        return assessment_status=='passed' and improvement.get('improved',False) and (incumbent_original or rank<incumbent_rank)
    return assessment_status == 'passed' and rank < incumbent_rank


def ties_with_original(improvement):
    """Nothing measured improved, so nothing was remediated and the
    candidate does not count as a result, even when it is not worse than the original."""
    return bool(improvement) and not improvement.get('improved') and not improvement.get('regressions')


def introduced_failures(original_audit, candidate_audit, limit=3):
    """Axe rules and Lighthouse audits that fail in the candidate but
    not in the original, with a few selectors, so a rolled-back proposal is not repeated."""
    def axe(audit):
        return {item.get('id'): item for item in (audit or {}).get('failures', []) if item.get('id')}
    def lighthouse(audit):
        return {item.get('audit'): item for item in (audit or {}).get('lighthouse_failures', []) if item.get('audit')}
    def selectors(item):
        nodes = item.get('nodes') or item.get('items') or []
        found = []
        for node in nodes:
            target = node.get('selector') or node.get('target')
            if isinstance(target, list): target = ' '.join(map(str, target))
            if target: found.append(str(target)[:200])
            if len(found) >= limit: break
        return found
    a0, a1 = axe(original_audit), axe(candidate_audit)
    l0, l1 = lighthouse(original_audit), lighthouse(candidate_audit)
    found = {'axe_rules': [{'rule': key, 'selectors': selectors(a1[key])} for key in sorted(set(a1) - set(a0))],
             'lighthouse_audits': [{'audit': key, 'selectors': selectors(l1[key])} for key in sorted(set(l1) - set(l0))]}
    # IBM by element: a new failing node under a rule the original already failed counts too.
    def ibm(audit):
        return {(item.get('rule'), str(node.get('html') or '')[:200]): node
                for item in (audit or {}).get('ibm_failures', []) or [] for node in item.get('nodes') or []}
    i0, i1 = ibm(original_audit), ibm(candidate_audit)
    new_ibm = [{'rule': rule, 'selector': (lambda t: ' '.join(map(str, t)) if isinstance(t, list) else str(t or ''))(i1[(rule, html)].get('target'))[:200], 'failure': str(i1[(rule, html)].get('failure') or '')[:300]}
               for rule, html in sorted(set(i1) - set(i0), key=str)][:limit * 2]
    if new_ibm:
        found['ibm_nodes'] = new_ibm
    return found


def content_feedback(retention):
    """Why a proposal lost too much of the page, naming the images and links it lacks: a percentage
    alone left the model guessing (tp-link.com/mx, six attempts with the same six images missing)."""
    text = ('\nRejected proposal kept %.1f %% of the source text, %.1f %% of its links and %.1f %% of its images '
            '(required: 90 %%, 85 %%, 85 %%). Keep every source content item, link and image; do not summarize '
            'or shorten the page.' % (retention['text_percent'], retention['links_percent'], retention['images_percent']))
    for key, label in (('missing_image_examples', 'images'), ('missing_link_examples', 'links')):
        if retention.get(key):
            text += ' Source ' + label + ' still missing: ' + json.dumps(retention[key], ensure_ascii=False) + '.'
    return text


def candidate_rank(distance,retention,visual,step,axe=None,lighthouse=None,*,fidelity_priority=True):
    def bounded(value):
        try: number=float(value)
        except (TypeError,ValueError): return 0.0
        return min(100.0,max(0.0,number)) if math.isfinite(number) else 0.0
    retention=retention or {}
    values=[bounded(retention.get(key,100.0)) for key in ('text_percent','links_percent','images_percent','dynamic_images_percent')]
    metrics=(float(axe) if axe is not None else 0.0,-float(lighthouse) if lighthouse is not None else 0.0)
    fidelity=(-min(values),-values[0])
    return (distance,*(fidelity+metrics if fidelity_priority else metrics+fidelity),-bounded(visual) if step<=3 else 0.0)


def rollback_feedback(best_feedback, applied_operations, candidate_distance, best_distance):
    """Keep rejection memory, not full prompts or stale rejected-page markup."""
    changes=[]; remaining=2400
    fields=('action','selector','name','value','css','javascript','html')
    for operation in applied_operations:
        change={field:str(operation[field])[:240] for field in fields if field in operation}
        truncated=[field for field in fields if field in operation and len(str(operation[field]))>240]
        if truncated: change['truncated_fields']=truncated
        encoded=json.dumps(change,ensure_ascii=False)
        if len(encoded)>remaining: break
        changes.append(change); remaining-=len(encoded)
    evidence={'rejected_gate_distance':candidate_distance,'retained_gate_distance':best_distance,
              'applied_changes':changes,'additional_changes_not_summarized':len(applied_operations)-len(changes)}
    return ('The previous attempt was rolled back. The current HTML and findings describe the retained best page, NOT the rejected page. '
            'Do not repeat these rejected changes; choose a different, narrowly scoped repair and continue recovering pending content/tasks. '
            'Rejected-attempt summary (long fields are explicitly abbreviated): '+json.dumps(evidence,ensure_ascii=False)
            +'\nPending feedback for the retained best page:\n'+best_feedback)
