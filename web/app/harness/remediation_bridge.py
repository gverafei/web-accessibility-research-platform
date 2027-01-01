"""Adapters for the restored SQL remediation loop; no second generation pipeline."""
import json
import hashlib
import os
import time
from pathlib import Path
from remediation_output_budget import FULL_DOCUMENT_OUTPUT_TOKENS
from remediation_interventions import four_policy, public_to_wire, wire_to_public
from .contracts import ContractError, MeasurementIncomplete, digest, model_snapshot
from .store import Store
from .engine import Engine, create_campaign, existing, once, active_method
from .environment import Environment
from .providers import Providers, BudgetStop, UncertainCall
from .controller import profile, distance, preserved, rule_level
from .selection import select
from .technical import assess, BASIS
from .evidence_verifier import verify
from .capture_admission import assess as admission

VERSION = 'sql-decisions-bridge-v10'


def scoped_workers(choices, selected_id, encoded=None):
    """Freeze an explicit experimental subset without editing the user's catalogue."""
    pool = [model_snapshot(c) for c in choices]
    if encoded is not None:
        try:
            ids = json.loads(encoded)
        except (TypeError, ValueError) as error:
            raise ContractError('Invalid experimental worker subset') from error
        known = {w['id'] for w in pool}
        if (not isinstance(ids, list) or not ids
                or any(not isinstance(i, str) or i not in known for i in ids)
                or len(ids) != len(set(ids))):
            raise ContractError('Choose distinct enabled workers for this experiment')
        pool = [next(w for w in pool if w['id'] == i) for i in ids]
    if selected_id not in {w['id'] for w in pool}:
        raise ContractError('The selected worker must belong to the experimental subset')
    return pool


def options(store, include_groups=True):
    groups = {}
    for row in store.list('campaign') if include_groups else ():
        group = row['data'].get('budget_group')
        if group:
            groups[group['id']] = group
    from rag_corpus import read_json
    corpora=store.list('corpus')
    collection=read_json('corpus.json').get('collection')
    active=[row for row in corpora if row['data'].get('metadata',{}).get('collection')==collection] if collection else corpora
    return {'corpora': active[-1:], 'groups': list(groups.values())}


def configure(store, settings, source, choice, values, *, frozen_source_binding=None):
    """Freeze GUI choices before a run is queued; credentials never enter evidence."""
    from remediation_model_choices import model_choices
    from .decision_models import catalogue, capture_choices
    pool = scoped_workers(model_choices(settings), choice['id'], values.get('harness_worker_ids'))
    controls = options(store, include_groups=not values.get('harness_budget_json'))
    corpus_id = values.get('harness_corpus')
    corpus = next((c for c in controls['corpora'] if c['id'] == corpus_id), None)
    group_id=values.get('harness_budget_group')
    group = next((g for g in controls['groups'] if g['id']==group_id),None) if group_id else (controls['groups'][-1] if controls['groups'] else None)
    if values.get('harness_budget_json'):
        from .preparation import budget_group
        group = budget_group(json.loads(values['harness_budget_json']))
    if not corpus or not group:
        raise ContractError('Choose a frozen corpus and an approved shared budget')
    from remediation_interventions import (VERSION as CURRENT_INTERVENTIONS, PRESERVATION_VERSION, public_to_wire, validate_version, four_policy)
    version=validate_version(values.get('intervention_version',CURRENT_INTERVENTIONS))
    public_level=int(values.get('preservation_level',0))+1
    level=public_to_wire(public_level)if four_policy(version) else public_level
    if values.get('harness_learning') == 'development' or values.get('harness_policy_id'):
        raise ContractError('Learned policies are retired; use Decisions without a policy')
    partition = values.get('harness_partition', 'development')
    if partition not in ('development', 'validation', 'test'):
        raise ContractError('Choose development, validation or test')
    policy_id = None
    selector = values.get('harness_selector', 'decisions')
    if selector != 'decisions':
        raise ContractError('The dynamic harness uses Decisions')
    verifier = next((w for w in capture_choices(settings) if w['id'] == values.get('harness_verifier') and w.get('vision')), None)
    if not verifier:
        raise ContractError('Choose an approved capture verification model')
    single = values.get('execution_mode') == 'single_shot'
    stage = 'remediation'
    group = dict(group, stage=stage)
    if stage not in group['stage_limits']:
        raise ContractError('The approved budget has no matching stage')
    category = source.get('site_category') or 'unknown'
    # Keep the category vocabulary consistent across development pages.
    categories = sorted({p.get('category') for c in store.list('curated_source')
                         for p in c['data'].get('candidates',[]) if p.get('category')})
    from classify_site_categories import CATEGORIES
    categories=sorted(set(categories)|set(CATEGORIES))
    if category != 'unknown' and category not in categories:
        categories.append(category)
    worker_id = choice['id']
    # P5 climbs a worker ladder when a route stalls. Unless the run allows
    # model escalation, the ladder keeps the selected model (it may still raise the reasoning
    # effort), so the model stays a controlled factor of the experiment.
    if level == 6 and values.get('p5_model_escalation') not in ('on', '1', 'true'):
        selected_model = next(w for w in pool if w['id'] == worker_id)['model']
        pool = [w for w in pool if w['model'] == selected_model]
    condition = {'id': 'zero-shot' if single else 'P'+str(level), 'level': level,
                 'worker_id': worker_id, 'selector': selector if level == 6 else 'fixed',
                 'controls': {'memory': False, 'guidance': not single}}
    amount = float(values['max_cost_usd']); seconds = int(values['max_execution_seconds'])
    from .contracts import number
    call_limit = number(values.get('harness_max_call_cost_usd', str(amount)), 'per-call cost budget', 0, amount)
    enabled_decisions = [d for d in catalogue(settings) if d['enabled']]
    decisions = (next((d for d in enabled_decisions if d['id'] == values.get('harness_decision_model')), None)
                 if values.get('harness_decision_model') else next((d for d in enabled_decisions if d['is_default']), None))
    if values.get('harness_decision_model') and not decisions:
        raise ContractError('Select an enabled decision model')
    study_id = values.get('harness_study_id') or 'slider-development'
    manifest = {'name': values.get('title') or 'Slider remediation', 'study_id': study_id,
        'seed': str(source['id']), 'mode': 'frozen', 'partition':partition, 'policy_id':policy_id,
        'source': {'kind':'urls','urls':[source.get('captured_url') or source['url']]},
        'workers':pool,'capture_verifier':verifier,'category_review_model':decisions if not single else None,'conditions':[condition], 'repetitions':1,
        'max_iterations':1 if single else int(values['max_iterations']),
        'time_policy':'finish-started-iteration-and-taxonomy-v1',
        'repair_budget':{'max_cost_usd':amount,'max_seconds':seconds,'max_calls':1 if single else 24,'max_output_tokens':FULL_DOCUMENT_OUTPUT_TOKENS,'max_call_cost_usd':call_limit},
        'review_budget':{'max_cost_usd':amount,'max_seconds':seconds,'max_calls':200,'max_output_tokens':1500,'max_call_cost_usd':call_limit},
        'campaign_cost_limit':amount, 'targets':{'max_axe':int(values['max_axe']), 'min_lighthouse':int(values['min_lighthouse']),
                   **({'max_ibm':int(values['max_ibm'])} if values.get('max_ibm') not in (None, '') else {}),
                   **({'min_ibm_score':int(values['min_ibm_score'])} if values.get('min_ibm_score') not in (None, '') else {})},
        'corpus_id':corpus_id, 'retriever':'mapped','top_k':int(values.get('rag_top_k',4)),
        'category_vocabulary':sorted(set(categories)),'decision_model':decisions,
        'orchestrator':model_snapshot(choice) if level==6 and selector=='structured' else None,
        # Candidates are measured like their source acquisition: same standard and screen size.
        'evaluator':{'axe_standard':source.get('source_axe_standard') or 'wcag22aa',
                     'viewport':source.get('source_viewport') or '1920x1080',
                     'browser_identity':source.get('source_browser_identity') or ''},
        'budget_group':group}
    from accessibility_taxonomy.contextual_judge import default_configuration, MIN_OUTPUT_TOKENS
    manifest.update(default_configuration(settings, decisions))
    manifest['review_budget']['max_output_tokens'] = MIN_OUTPUT_TOKENS
    if values.get('stop_at_perfect_audit') in ('1', 'on', True):
        manifest['stop_at_perfect_audit'] = True
    if four_policy(version):
        manifest['record_experience'] = False
        manifest['diagnosis_policy'] = 'disabled' if single else 'adaptive'
        manifest['intervention_version']=version
        manifest['native_control_state_required']=True
        manifest['source_repeatability_required']=True
        if not single:
            from coordinated_role_validation import VERSION as PATCH_VALIDATION_VERSION
            manifest['patch_validation_version'] = PATCH_VALIDATION_VERSION
            manifest['candidate_review_mode']='diagnostic-only'
            manifest['refinement_policy']='budget-only-progress'
            from .iteration_policy import VERSION as ITERATION_POLICY
            from .time_policy import CANDIDATE_BOUNDARY
            manifest['iteration_policy'] = ITERATION_POLICY
            manifest['time_policy'] = CANDIDATE_BOUNDARY
            manifest['max_generation_attempts_per_candidate'] = number(
                values.get('max_generation_attempts_per_candidate', 20),
                'Attempts per candidate', 1, 1000, True)
            if 'stop_at_perfect_audit' not in values:
                manifest['stop_at_perfect_audit'] = True
            manifest['stop_at_targets'] = values.get('stop_at_targets', True) in (True, '1', 'on')
            manifest['targets_enabled'] = values.get('targets_enabled', '1') not in (False, '0', 'off')
            if level == 6:
                from .prompt_policy import VERSION as PROMPT_POLICY
                manifest['worker_prompt_policy'] = PROMPT_POLICY
        condition['public_level']=public_level
        condition['id']='zero-shot' if single else 'P'+str(public_level)
    # Study options, off by default. They enter the manifest only when chosen, so every other
    # run keeps its identity.
    if values.get('record_source_verdict') in ('on', '1', True):
        manifest['source_review_mode'] = 'record-only'
    if values.get('skip_accessibility_review') in ('on', '1', True):
        if level == 6:
            raise ContractError('P5 chooses its policy from the accessibility review; keep it on or choose P1–P4')
        manifest['accessibility_review'] = 'off'
    if values.get('skip_interface_verification') in ('on', '1', True):
        manifest['interface_verification'] = 'off'
    if values.get('use_captured_image_sizes') in ('on', '1', True):
        manifest['candidate_image_sizes'] = 'captured'
    if values.get('harness_experience_library'):
        raise ContractError('Cross-run remediation history is unavailable')
    if frozen_source_binding is not None:
        if frozen_source_binding.get('sql_source_id') != source['id']:
            raise ContractError('Frozen source binding does not match the selected acquisition')
        manifest['frozen_source_binding'] = frozen_source_binding
    row = create_campaign(store,manifest)
    from urllib.parse import urlsplit
    store.assign_domain(row['data']['study_id'], urlsplit(manifest['source']['urls'][0]).hostname.lower().removeprefix('www.'), partition)
    store.checkpoint(row['id'],{'status':'externally_managed','stage':'remediation','runs':[], 'pages':[]})
    return {'version':VERSION,'intervention_version':version,'campaign_id':row['id'],'single_shot':single,
            'category':category,'category_source':source.get('site_category_source') or 'unclassified',
            'rag_enabled':not single and values.get('act_grounding','on')!='off',
            'verified_cache':values.get('verified_cache','on')!='off',
            'sql_source_id':source['id']}



# The policy selector chooses a route; it needs how many contextual
# findings remain and of which kind, not each element's markup. Full findings stayed in
# every decision (sohu P5: ~270k input tokens per decision, more than all generation),
# while the generator still receives them through its own repair context.
SELECTOR_FINDING_EXAMPLES = 6


def _finding_summary(row):
    row = row.get('prior_finding') or row
    element = (row.get('context') or {}).get('element') or {}
    return {key: value for key, value in {
        'type': row.get('type'), 'method': row.get('method'), 'impact': row.get('impact'),
        'rule': row.get('rule') or row.get('rule_id'), 'tag': element.get('tag'),
        'text': (element.get('text') or '')[:80] or None,
    }.items() if value is not None}


def selector_findings(findings):
    from collections import Counter
    if not isinstance(findings, dict):
        return findings
    bounded = {key: value for key, value in findings.items()
               if key not in ('unresolved_prior_findings', 'failed_opportunities')}
    unresolved = findings.get('unresolved_prior_findings') or []
    failed = findings.get('failed_opportunities') or []
    bounded['unresolved_prior_finding_count'] = findings.get('unresolved_prior_finding_count', len(unresolved))
    bounded['unresolved_prior_findings'] = [_finding_summary(row) for row in unresolved[:SELECTOR_FINDING_EXAMPLES]]
    bounded['unresolved_prior_findings_by_type'] = dict(Counter(_finding_summary(row).get('type') or 'unknown' for row in unresolved).most_common(12))
    bounded['unresolved_prior_findings_unmatched'] = sum(1 for row in unresolved if row.get('current_opportunity') is None)
    bounded['failed_opportunity_count'] = len(failed)
    bounded['failed_opportunities_by_type'] = dict(Counter(row.get('type') or 'unknown' for row in failed).most_common())
    bounded['failed_opportunities'] = [_finding_summary(row) for row in failed[:SELECTOR_FINDING_EXAMPLES]]
    bounded['selector_projection'] = 'counts-and-examples-v1'
    return bounded

UNPRODUCTIVE_RUN_LIMIT = 4
REVIEW_OFF = 'Accessibility review turned off for this run'


class Bridge:
    def __init__(self, config, run, settings, store=None, environment=None, providers=None):
        self.config, self.sql_run, self.settings = config, run, settings
        self.store = store or Store()
        self.campaign = self.store.get(config['campaign_id'])
        self.cid=self.campaign['id']
        self.rid='sql-run-'+str(run['id'])
        from .versions import snapshot
        from .execution_recovery import resolve_manifest
        self.manifest, self.execution_revision = resolve_manifest(
            self.store, self.campaign, config.get('execution_revision_id'), snapshot(), self.rid)
        active_method(self.manifest)
        self.condition=self.manifest['conditions'][0]
        self.environment=environment or Environment(self.store)
        self.environment.evaluator_revision_id = config.get('evaluator_revision_id')
        self.environment.viewport = (self.manifest.get('evaluator') or {}).get('viewport') or '1920x1080'
        self.environment.browser_identity = (self.manifest.get('evaluator') or {}).get('browser_identity') or ''
        self.providers=providers or Providers(self.store,self.manifest,self.cid,settings)
        # Waiting for a place in the evaluator is excluded from the run's time, like moderation.
        self.environment.wait_sink = self.providers.exclude
        self.engine=Engine(self.store,settings,environment=self.environment)
        self.state=self.store.checkpoint(self.rid)[0]
        self.number=0; self.call_index=0; self.audit_record=None; self.verification=None

    def prepare(self, source, rendered, screenshot, source_file):
        """Prepare the original, one run of the same page at a time.

        Runs of one page share its evidence records. Two that started together measured it twice and
        the second one stopped: 'Evidence identifier already names different content' (24 Dec 2026).
        Now it waits and reuses what the first one stored."""
        # By content: an acquisition reused from the cache has another number and the same records.
        with self.store.named_lock('source-preparation-' + digest([source, rendered])):
            return self._prepare(source, rendered, screenshot, source_file)

    def _acquisition_verdict(self):
        """The admission that the acquisition of this same source already received, or None.

        After a change of version its evidence has another identity, and asking the model again gave a
        borderline page the opposite answer (one site, 26 Dec 2026)."""
        ident=self.sql_run.get('source_verification_id')
        if not ident:return None
        try:record=self.store.get(ident)
        except KeyError:return None
        same=(record['data'].get('model') or {}).get('id')==(self.manifest['capture_verifier'] or {}).get('id')
        return record if same and record['data'].get('status')=='admitted' else None

    def _prepare(self, source, rendered, screenshot, source_file):
        from .source_recovery import recover
        from . import frozen_source
        def require_native_reference():
            if self.manifest.get('native_control_state_required'):
                frozen_source.require_native_reference(self.capture)
        from urllib.parse import urlsplit
        origin = self.sql_run.get('captured_url') or self.sql_run['source_url']
        # Split protection precedes freezing, verification and all provider calls.
        self.store.assign_domain(self.manifest['study_id'],urlsplit(origin).hostname.lower().removeprefix('www.'),self.manifest['partition'])
        from .source_binding import resolve
        bound=None
        if self.manifest.get('frozen_source_binding') is not None:
            bound=resolve(self.store,self.manifest['frozen_source_binding'],
                          self.config['sql_source_id'],self.environment.binding_runtime(self.cid))
        if bound:
            self.capture=bound['capture'];self.baseline=bound['baseline']
            require_native_reference()
            check=bound['check'];source=bound['source'];identity=bound['identity']
        else:
            identity='sql-source-'+digest({'source':source,'rendered':rendered,'screenshot':Path(screenshot).read_bytes().hex(),
                                        'runtime':self.manifest['runtime_snapshot']})[:32]
            self.capture=existing(self.store,identity+'-capture')
            if not self.capture:
                self.capture=self.environment.freeze_source('http://dataset-server:8080/remediations/'+str(self.sql_run['id'])+'/source-baseline.html',
                    self.sql_run.get('captured_url') or self.sql_run['source_url'],source,rendered,screenshot,self.cid,identity+'-capture')
            require_native_reference()
            self.capture,source,self.baseline,check=frozen_source.measure(
                self.store,self.environment,self.capture,source,self.cid,identity,self.manifest['evaluator'])
        if self.manifest.get('source_repeatability_required'):
            self.capture,source,self.baseline,check,repeated=frozen_source.repeat(
                self.store,self.environment,self.capture,source,self.baseline,check,self.cid,identity,self.manifest['evaluator'])
            self.source_repeatability=repeated
            # Capture recovery changes the reference being verified. Never
            # reuse an earlier visual judgment under its original identifier.
            identity+='-repeatable-'+digest({'capture':self.capture['id'],'audit':self.baseline['id'],'proof':repeated['id']})[:16]
        visible=admission(source,self.capture['data'])
        if visible['status']!='passed':
            raise ContractError('Stored source is not an admitted user-facing page: '+str(visible['reasons']))
        interface_check=self.manifest.get('interface_verification')!='off'
        accepted=self._acquisition_verdict()
        # One given to the copy rebuilt from the rendered page says nothing about the first copy.
        rebuilt=accepted and accepted['id'].endswith('-rendered-context-verification')
        verification=verify(self.store,self.providers,self.rid,identity+'-verification',self.capture,self.baseline,check,self.manifest['capture_verifier'],interface_check=interface_check,earlier=None if rebuilt else accepted)
        source_admission = None
        if self.execution_revision and self.execution_revision['data'].get('source_admission_id'):
            from .source_admission import validate
            source_admission = validate(self.store, self.campaign, self.rid,
                self.execution_revision['data']['source_admission_id'], verification['id'])
        # A study that measures the verification itself must not lose the pages it rejects.
        record_only=self.manifest.get('source_review_mode')=='record-only'
        if verification['data']['status']!='admitted' and not source_admission and not record_only:
            recovered=recover(self.store,self.environment,self.capture,source,self.baseline,check,self.cid,identity,self.manifest['evaluator'],verification=verification)
            if recovered[0]['id']!=self.capture['id']:
                self.capture,source,self.baseline,check=recovered
                verification=verify(self.store,self.providers,self.rid,identity+'-rendered-context-verification',self.capture,self.baseline,check,self.manifest['capture_verifier'],interface_check=interface_check,earlier=accepted)
        self.source_verdict=verification['data']['status'] if record_only else 'admitted'
        if verification['data']['status']!='admitted' and not source_admission and not record_only:
            raise ContractError('Capture/replay verification blocked repair: '+verification['data']['rationale'])
        category_model=self.manifest.get('category_review_model')
        category_record=None
        if category_model:
            from .category_review import review
            category_ident='category-source-'+digest({'sql_source_id':self.config['sql_source_id'],'source':source,'model':category_model})
            observation={'id':self.config['sql_source_id'],'url':self.sql_run.get('source_url') or self.capture['data']['captured_url'],
                'site_category':self.config['category'],'site_category_source':self.config['category_source']}
            category_record=review(self.store,self.providers,self.rid,category_ident,category_model,observation,source)
            self.config=dict(self.config,category=category_record['data']['category'],category_source=category_record['id'])
        self.original=source; self.url=self.capture['data']['captured_url']
        context=profile(source,self.baseline['data'],self.url) | {k:self.config[k] for k in ('category','category_source')}
        self.context=context
        self.page=once(self.store,'page',{'capture_id':self.capture['id'],'audit_id':self.baseline['id'],
            'original_id':self.capture['data']['replay_source_id'],'source':{'url':self.url,'sql_source_id':self.config['sql_source_id']},
            'profile':context,'partition':self.manifest['partition'],
            **({'source_admission_id':source_admission['id']} if source_admission else {}),
            'verification_id':verification['id'],'category_review_id':category_record['id'] if category_record else None},self.cid,self.rid+'-page')
        if not self.state:
            d = distance(self.baseline['data']['axe'], self.baseline['data']['lighthouse'], self.manifest['targets'], self.baseline['data'].get('ibm'), self.baseline['data'].get('ibm_score'))
            incumbent={'source_id':self.page['data']['original_id'],'audit_id':self.baseline['id'],'distance':d,'original':True,'admissible':True,'technical':'passed','case_id':None}
            self.state={'status':'running','started':time.time(),'iteration':0,'stagnant':0,'policy_id':None,'incumbent':incumbent,'attempts':[]}
            once(self.store,'run',{'page_id':self.page['id'],'condition_id':self.condition['id'],'partition':self.manifest['partition'],
                'repetition':0,'policy_id':self.state['policy_id'],'sql_run_id':self.sql_run['id']},self.cid,self.rid)
            self.persist()
        else:
            # After a restart, the time the worker was off is not repair time.
            used=float(self.sql_run.get('execution_seconds') or 0)
            if used: self.state['started']=max(self.state['started'],time.time()-used)
        self.providers.repair_deadline=self.state['started']+getattr(self.providers,'moderation_wait',0.0)+self.manifest['repair_budget']['max_seconds']
        from .audit_files import readable_raw_result
        return readable_raw_result(self.store, self.baseline)

    def prepared_source(self, source_file):
        """Use exactly the admitted original for every worker and preservation check."""
        frozen = self.store.read_blob(self.page['data']['original_id'])
        if frozen != self.original.encode('utf-8'):
            raise ContractError('Admitted source artifact and worker input differ')
        Path(source_file).write_bytes(frozen)
        return self.original

    def persist(self):
        self.store.checkpoint(self.rid,self.state)

    def record_unchanged_proposal(self, parent_document, feedback, patch, rationale=""):
        """Keep paid evidence without inventing a second measurement or candidate."""
        parent = self.state.get('branch') if self.level >= 4 else None
        parent = parent or self.state['incumbent']
        if self.store.read_blob(parent['source_id']).decode() != parent_document:
            raise ContractError('Unchanged proposal does not match its measured parent')
        record = once(self.store, 'proposal_noop', {
            'run_id': self.rid, 'iteration': self.number,
            'level': self.level, 'worker_id': self.worker['id'],
            'decision_id': self.decision['id'], 'parent_source_id': parent['source_id'],
            'parent_audit_id': parent['audit_id'], 'feedback': feedback,
            'patch': patch, 'proposal_rationale': str(rationale)[:600], 'consumption': self.costs(),
            'evaluated': False, 'reason': 'unchanged_measured_document',
        }, self.cid, self.attempt_id + '-noop')
        from remediation_completion import NOOP_FEEDBACK
        if record['id'] not in self.state.get('unmeasured_proposals', []):
            self.state['noop_streak'] = self.state.get('noop_streak', 0) + 1
        return self._finish_unmeasured_proposal(record, feedback, NOOP_FEEDBACK)

    def _finish_unmeasured_proposal(self, record, feedback, model_feedback):
        ids = self.state.setdefault('unmeasured_proposals', [])
        if record['id'] not in ids:
            ids.append(record['id'])
            self.state['empty_patch_count'] = self.state.get('empty_patch_count', 0) + 1
            self.state['unproductive_since_measured'] = self.state.get('unproductive_since_measured', 0) + 1
        self.state['last_noop'] = {key: record['data'][key]
                                   for key in ('iteration', 'level', 'worker_id', 'proposal_rationale')}
        self.state['last_noop']['feedback'] = model_feedback
        self.state['iteration'] = self.number
        self.state['feedback'] = feedback
        if self.state.get('loop_context'):
            self.state['loop_context'].update(completed_iteration=self.number, feedback=feedback)
        self.persist()
        self.providers.completion_stage = None
        return record

    def record_invalid_proposal(self, feedback, response_path):
        """Count an inapplicable paid output without a page, audit, or regenerated response."""
        self.state['noop_streak'] = 0
        from .iteration_policy import counts_candidates
        if self.condition['level'] != 6 and not counts_candidates(self.manifest):
            return None
        record = once(self.store, 'proposal_invalid', {
            'run_id': self.rid, 'iteration': self.number, 'level': self.level,
            'worker_id': self.worker['id'], 'decision_id': self.decision['id'],
            'response_path': str(response_path), 'feedback': feedback,
            'proposal_rationale': 'Invalid or inapplicable output; measured incumbent unchanged.',
            'consumption': self.costs(), 'evaluated': False, 'reason': 'invalid_output',
        }, self.cid, self.attempt_id + '-invalid')
        return self._finish_unmeasured_proposal(record, feedback, feedback)

    def previously_measured_candidate(self, candidate):
        """Recognize exact outputs already measured under this execution segment."""
        attempts = self.state.get('attempts', [])
        revision = getattr(self, 'execution_revision', None)
        if revision:
            attempts = attempts[len(revision['data']['prior_attempt_ids']):]
        encoded = candidate.encode('utf-8')
        for ident in reversed(attempts):
            record = self.store.get(ident)
            attempt = record['data']
            if (record['kind'] != 'attempt' or record['campaign'] != self.cid
                    or attempt.get('run_id') != self.rid):
                raise ContractError('Repeated-output lookup requires this run recorded attempts')
            audit = self.store.get(attempt['audit_id'])['data']
            if (audit.get('status') == 'completed'
                    and self.store.read_blob(attempt['source_id']) == encoded):
                return {'attempt_id': ident, 'source_id': attempt['source_id'],
                        'audit_id': attempt['audit_id']}
        return None

    def record_repeated_proposal(self, candidate, measured, feedback, patch, rationale=''):
        """Retain the response and earlier measurement without another candidate."""
        if measured != self.previously_measured_candidate(candidate):
            raise ContractError('Repeated proposal must match its recorded complete measurement')
        parent = self.state.get('branch') if self.level >= 4 else None
        parent = parent or self.state['incumbent']
        record = once(self.store, 'proposal_noop', {
            'run_id': self.rid, 'iteration': self.number,
            'level': self.level, 'worker_id': self.worker['id'],
            'decision_id': self.decision['id'],
            'parent_source_id': parent['source_id'], 'parent_audit_id': parent['audit_id'],
            'reused_attempt_id': measured['attempt_id'],
            'reused_source_id': measured['source_id'], 'reused_audit_id': measured['audit_id'],
            'feedback': feedback, 'patch': patch,
            'proposal_rationale': str(rationale)[:600], 'consumption': self.costs(),
            'evaluated': False, 'reason': 'previously_measured_candidate',
        }, self.cid, self.attempt_id + '-noop')
        from remediation_completion import REPEATED_PROPOSAL_FEEDBACK
        return self._finish_unmeasured_proposal(record, feedback, REPEATED_PROPOSAL_FEEDBACK)

    def repeated_unchanged_documents(self):
        """Close a measured document plateau without another paid advisory.

        Audit ties alone are insufficient. Require three actual documents from
        the same fixed intervention, allowing the first proposal two corrections.
        """
        attempts = self.state.get('attempts', [])
        revision = getattr(self, 'execution_revision', None)
        if revision:
            # A corrected instrument must get a chance to act. Earlier no-op
            # documents remain recorded and still count toward the attempt cap.
            attempts = attempts[len(revision['data']['prior_attempt_ids']):]
        if len(attempts) < 3:
            return False
        records = [self.store.get(ident)['data'] for ident in attempts[-3:]]
        levels = {record.get('level') for record in records}
        from remediation_interventions import active_wires
        if len(levels) != 1 or not levels.issubset(set(active_wires(self.manifest))):
            return False
        documents = [self.store.read_blob(record['source_id']) for record in records]
        return bool(documents[0]) and all(document == documents[0] for document in documents[1:])

    def block_stalled_dynamic_action(self, reason):
        """Retire one measured no-op route while keeping other P5 routes available."""
        attempts = self.state.get('attempts', [])
        noop = self.state.get('last_noop')
        if not attempts and not noop:
            return
        last = (noop if noop and self.state.get('empty_patch_count')
                else self.store.get(attempts[-1])['data'])
        public_level = (wire_to_public(last['level'])
                        if four_policy(self.manifest.get('intervention_version'))
                        else last['level'])
        action = f"P{public_level}:{last['worker_id']}"
        blocked = self.state.setdefault('blocked_actions', [])
        if action not in blocked:
            blocked.append(action)
        self.state['empty_patch_count'] = 0; self.state['noop_streak'] = 0
        self.state['last_stalled_action'] = {'action': action, 'reason': reason}
        self.persist()

    def regeneration_size(self):
        """Whether P3/P4 can rewrite this page without summarizing it."""
        if 'regeneration_size' not in self.state:
            from .regeneration_size import estimate
            self.state['regeneration_size']=estimate(getattr(self,'original',None) or '')
            once(self.store,'regeneration_size',dict(self.state['regeneration_size'],run_id=self.rid),self.cid,self.rid+'-regeneration-size')
        return self.state['regeneration_size']

    def measure_patch_persistence(self):
        """Record whether page scripts kept the applied attribute patches."""
        if self.level>=4:
            return None
        operations=(getattr(self,'last_patch_result',None) or {}).get('applied') or []
        html=self.measured_dom(self.audit_record) if operations else None
        if html is None:
            return None
        from .patch_persistence import check
        result=check(operations,html)
        if result:
            once(self.store,'patch_persistence',dict(result,run_id=self.rid,audit_id=self.audit_record['id']),self.cid,self.attempt_id+'-patch-persistence')
        return result

    def measured_dom(self,audit):
        """The page as the evaluator rendered it for an audit, or None."""
        rendered=(audit['data'].get('artifacts') or {}).get('rendered')
        try:
            return self.store.read_blob(rendered).decode('utf-8','replace') if rendered else None
        except (KeyError,OSError):
            return None

    def measure_unreachable(self,source):
        """Record findings on elements only page scripts create."""
        if self.level>=4 or self.condition.get('level')!=6:
            return None
        from .patch_persistence import unreachable_findings
        result=unreachable_findings(self.audit_record['data'],source,self.measured_dom(self.audit_record))
        if result:
            once(self.store,'unreachable_findings',dict(result,run_id=self.rid,audit_id=self.audit_record['id']),self.cid,self.attempt_id+'-unreachable')
        return result

    def baseline_reach(self):
        """Measure, before the first decision, whether the original's findings
        name elements the editable source contains. loobygamesonline.com: the four findings were
        cells of a table a script fills; four P2 proposals were rejected before P5 could know."""
        if self.condition.get('level')!=6 or 'baseline_reach' in self.state:
            return
        from .patch_persistence import unreachable_findings
        result=unreachable_findings(self.baseline['data'],getattr(self,'original',None) or '',self.measured_dom(self.baseline))
        self.state['baseline_reach']=bool(result)
        if result:
            once(self.store,'unreachable_findings',dict(result,run_id=self.rid,audit_id=self.baseline['id'],scope='original'),
                 self.cid,self.rid+'-baseline-unreachable')
            if result.get('systematic'):
                self.unreachable=result
                self.retire_patch_routes()

    def record_unmatched_proposal(self, unmatched, total):
        """Proposals whose every operation names elements absent from the
        editable source (3ds.com: IBM reports positional paths, so the baseline check cannot see
        them). Two such proposals retire the patch routes as unreachable findings do."""
        if self.condition.get('level')!=6:
            return
        streak=self.state.get('unmatched_streak',0)+1 if unmatched and len(unmatched)==total else 0
        self.state['unmatched_streak']=streak
        if streak>=2:
            self.unreachable={'version':'unmatched-proposals-v1','targets':total,'missing':len(unmatched),
                              'examples':unmatched[:6],'systematic':True}
            self.retire_patch_routes()

    def regeneration_limit(self):
        """Regenerations tried before P5 may stop. While only the original is available, the run
        has no result yet: hel.fi stopped after two (IBM 28, then 1, both losing keyboard
        controls) with seven candidates and most of the budget left."""
        return 4 if (self.state.get('incumbent') or {}).get('original') else 2

    def retire_patch_routes(self):
        """P5: when page scripts overwrite patches, or create the elements the findings name,
        patching cannot progress; leave regeneration."""
        result=getattr(self,'patch_persistence',None)
        unreachable=getattr(self,'unreachable',None)
        if not (result and result.get('systematic')) and unreachable and unreachable.get('systematic'):
            result={'version':unreachable['version'],'checked':unreachable['targets'],'lost':unreachable['missing'],
                    'examples':unreachable['examples'],'systematic':True,'cause':'findings_on_script_created_elements'}
        if not (result and result.get('systematic')):
            return
        self.state['patch_persistence']=result
        if self.condition.get('level')!=6:
            return
        # Retire patches only when a regeneration can take over; a page
        # too large to regenerate keeps P1/P2 (space.com was left with stop as its only action).
        if not self.regeneration_size()['fits']:
            self.state['patch_persistence']=dict(result,routes_kept='regeneration_does_not_fit')
            return
        # Measured defects remain and patching cannot reach them: the planner may not stop until
        # a regenerated candidate is retained or two regenerations were measured.
        if 'required_regenerations' not in self.state:
            self.state['regeneration_required']=True
        blocked=self.state.setdefault('blocked_actions',[])
        for public in (1,2):
            for worker in self.manifest['workers']:
                action=f'P{public}:{worker["id"]}'
                if action not in blocked:
                    blocked.append(action)
        self.state['last_stalled_action']={'action':'P1/P2','reason':(
            'page scripts create %d of %d elements named by the findings; they are absent from the editable source'
            if result.get('cause')=='findings_on_script_created_elements' else
            'page scripts overwrote %d of %d patched attributes in the audited DOM')%(result['lost'],result['checked'])}

    def dynamic_selection_feedback(self):
        """Bound measured evidence before it reaches the advisory selector."""
        report = self.state.get('last_candidate_report') or {}
        costs = self.costs()
        feedback = {
            'original': report.get('original'),
            'candidate': report.get('candidate'),
            'candidate_retained': report.get('retained'),
            'content_retention': report.get('content_retention'),
            'remaining_taxonomy_failures': report.get('remaining_taxonomy_failures'),
            'taxonomy_coverage': report.get('taxonomy_coverage'),
            'remaining_lighthouse_failures': (report.get('remaining_lighthouse_failures') or [])[:8],
            # Page scripts that overwrite patches make P1/P2 unable to progress (routes retired).
            'patch_persistence': self.state.get('patch_persistence'),
            'functional_status': report.get('functional_status'),
            'functional_reasons': (report.get('functional_reasons') or [])[:8],
            'visual_status': report.get('visual_status'),
            'visual_impact': report.get('visual_impact'),
            'visual_warnings': (report.get('visual_warnings') or [])[:8],
            'destination_repairs_count': len(report.get('destination_repairs') or []),
            'recent_attempts': self.state.get('progress_history', [])[-3:],
            'last_stalled_action': self.state.get('last_stalled_action'),
            'unmeasured_proposal': (self.state.get('last_noop')
                                   if self.state.get('empty_patch_count') else None),
            'consumption': {key: costs[key] for key in ('cost_usd', 'input_tokens', 'output_tokens', 'known')},
        }
        current = self.state.get('current_contextual_evidence')
        if current:
            feedback.update(
                remaining_taxonomy_failures=current['taxonomy_failed'],
                taxonomy_coverage=current['taxonomy_coverage'],
                contextual_findings=selector_findings(current),
            )
        return feedback

    def prepare_dynamic_context(self):
        """Resolve the current document's cached findings before selecting a route."""
        audit = self.store.get(self.state['incumbent']['audit_id'])
        measuring_original = audit['id'] == self.baseline['id'] and not self.state.get('original_census_seconds')
        began = time.time()
        evidence = self.contextual_evidence_for(audit['id'])
        if measuring_original:
            # The census of the original is the measurement every run needs at its end, not repair
            # work: on a page with thousands of questions it took 753 of the 900 repair seconds
            # (purplant.es #361). It is excluded from the repair time like moderation waits, and kept.
            seconds = time.time() - began
            self.state['original_census_seconds'] = round(seconds, 3)
            self.providers.exclude(seconds)
        self.state['current_contextual_evidence'] = evidence
        self.state['incumbent_contextual_report'] = {
            'candidate': {key: audit['data'][key] for key in ('axe', 'lighthouse')},
            'remaining_taxonomy_failures': evidence['taxonomy_failed'],
            'taxonomy_coverage': evidence['taxonomy_coverage'],
            'unresolved_prior_finding_count': evidence['unresolved_prior_finding_count'],
        }
        self.persist()

    def contextual_evidence_for(self, audit_id):
        from .dynamic_objectives import load_evidence
        return load_evidence(self.store, self.providers, self.rid, self.cid,
            self.baseline, self.store.get(audit_id), self.url,
            self.manifest['decision_model'], self.capture)

    def begin_iteration(self, number):
        from .time_policy import ITERATION_BOUNDARY,CANDIDATE_BOUNDARY
        from .iteration_policy import counts_candidates, candidate_limit_reached, generation_limit_reached, correcting_proposal
        from .run_stop import requested, REASON
        sql_run = getattr(self, 'sql_run', {})
        if sql_run.get('id') is not None and requested(self.store, sql_run['id']):
            self.state['stop_reason_override'] = REASON
            self.persist()
            return None, None
        if number == 1:
            self.baseline_reach()
        candidate_policy = counts_candidates(self.manifest)
        if candidate_limit_reached(self.manifest, self.state):
            self.state['stop_reason_override'] = 'Evaluated candidate limit reached'
            self.persist()
            return None, None
        if candidate_policy and generation_limit_reached(self.manifest, self.state, number):
            limit = self.manifest['max_generation_attempts_per_candidate']
            self.state['stop_reason_override'] = (
                f'Generation attempt limit reached: {limit} attempts without another evaluable candidate')
            self.persist()
            return None, None
        revision = getattr(self, 'execution_revision', None)
        first_recovered_iteration = bool(revision and number == revision['data']['completed_iteration'] + 1)
        if first_recovered_iteration:
            self.state['empty_patch_count'] = 0; self.state['noop_streak'] = 0
        dynamic = getattr(self, 'condition', {}).get('level') == 6
        contextual_dynamic = dynamic and four_policy(self.manifest.get('intervention_version'))
        from accessibility_taxonomy.consistency import pending, STOP_REASON
        if contextual_dynamic and pending(self.state):
            self.state['stop_reason_override'] = STOP_REASON
            self.persist()
            return None, None
        if dynamic and self.state.get('stagnant', 0) >= 2 and self.state.get('attempts'):
            self.block_stalled_dynamic_action('two_measured_nonimprovements')
        # Without targets P5 ends, like the fixed policies, after three
        # consecutive candidates without a retained gain.
        from .progress_continuation import PLATEAU_CANDIDATES
        if (dynamic and not self.manifest.get('targets_enabled', True)
                and self.state.get('stagnant', 0) >= PLATEAU_CANDIDATES and self.state.get('attempts')):
            self.state['stop_reason_override'] = 'Three consecutive candidates did not improve the best result'
            self.persist()
            return None, None
        # Proposals that give no evaluable candidate (invalid output or no
        # effective edit) are not candidates. Across the re-run, a measured candidate followed at
        # most one of them (38 of 39 cases; the other was skype before 5e130fa); a third never
        # did. Two in a row retire the route (P5) or end the run (fixed policies), and four since
        # the last measured candidate end a P5 run too, so it cannot cycle through every worker
        # (amazonvideo: 12 proposals and US$0.38 without a candidate).
        if dynamic and self.state.get('unproductive_since_measured', 0) >= UNPRODUCTIVE_RUN_LIMIT:
            self.state['stop_reason_override'] = (
                f'{UNPRODUCTIVE_RUN_LIMIT} proposals in a row gave no evaluable candidate')
            self.persist()
            return None, None
        if self.state.get('empty_patch_count', 0) >= 2:
            if dynamic:
                self.block_stalled_dynamic_action('two_empty_patches')
            else:
                self.state['stop_reason_override'] = 'Two patch proposals made no effective change after a corrective opportunity'
                self.persist()
                return None, None
        if self.manifest.get('attempt_limit') and number>self.manifest['attempt_limit']:
            self.state['stop_reason_override']='Practical repair attempt limit reached'
            self.persist()
            return None,None
        if not candidate_policy and self.repeated_unchanged_documents():
            if dynamic:
                self.block_stalled_dynamic_action('three_identical_documents')
            else:
                self.state['stop_reason_override'] = 'Three measured proposals produced identical HTML'
                self.persist()
                return None, None
        self.providers.completion_stage = None
        started_before_deadline = bool(first_recovered_iteration and any(
            call['id'] in revision['data'].get('prior_call_ids', [])
            and call['logical_key'].startswith(self.rid + '-attempt-' + str(number - 1) + ':call:')
            and call['created'] <= self.state['started'] + getattr(self.providers,'moderation_wait',0.0) + self.manifest['repair_budget']['max_seconds']
            for call in self.providers.ledger.rows(self.cid, self.rid)))
        if ((number > 1 or candidate_policy) and self.manifest.get('time_policy') in (ITERATION_BOUNDARY,CANDIDATE_BOUNDARY)
                and (time.time()-self.state['started']-getattr(self.providers,'moderation_wait',0.0)) >= self.manifest['repair_budget']['max_seconds']
                and not started_before_deadline):
            if candidate_policy:
                self.state['stop_reason_override'] = 'Execution time limit reached'
                self.persist()
            return None, None
        self.providers.begin_completion_stage('iteration', self.rid)
        self.number=number; self.call_index=0
        if contextual_dynamic:
            self.prepare_dynamic_context()
        incumbent=self.state['incumbent']; audit=self.store.get(incumbent['audit_id'])['data']
        # An original that already meets every target (without targets:
        # Axe 0, Lighthouse 100, no IBM violations) has nothing measurable to repair; no model
        # call is made and the original is the accepted result.
        if (incumbent.get('original') and not self.state.get('attempts') and number == 1
                and not self.state.get('empty_patch_count') and self.manifest.get('targets')):
            from .progress_continuation import targets_met
            if targets_met(audit, self.manifest['targets']):
                self.state['stop_reason_override'] = 'The original has no measured defects; nothing to remediate'
                self.persist()
                return None, None
        if (candidate_policy and self.manifest.get('stop_at_perfect_audit')
                and self.state.get('attempts') and not incumbent.get('original')
                and audit['axe'] == 0 and audit['lighthouse'] == 100):
            self.state['stop_reason_override'] = 'Perfect audit targets reached; final assessments follow'
            self.persist()
            return None, None
        # Once a retained candidate meets the configured
        # targets, stop before paying for further proposals or their retries.
        if (candidate_policy and self.manifest.get('stop_at_targets')
                and self.state.get('attempts') and not incumbent.get('original')
                and incumbent.get('admissible')):
            from .progress_continuation import targets_met
            if targets_met(audit, self.manifest['targets']):
                self.state['stop_reason_override'] = ('targets_met_stop_requested' if self.manifest.get('targets_enabled', True)
                                                      else 'Nothing measurable left to repair (Axe 0, Lighthouse 100, no IBM violations)')
                self.persist()
                return None, None
        context=profile(self.store.read_blob(incumbent['source_id']).decode(),audit,self.url) | {k:self.config[k] for k in ('category','category_source')}
        selection_state={'axe':audit['axe'],'distance':incumbent['distance'],'iteration':number-1,'max_iterations':self.manifest['max_iterations'],
            'stagnant':self.state['stagnant'],'continuation_potential':self.state.get('continuation_potential',False),
            'continuation_reasons':self.state.get('continuation_reasons',[]),'initial_level':rule_level(self.page['data']['profile']),
            'cost_remaining':max(0,1-self.costs()['cost_usd']/max(.000001,self.manifest['repair_budget']['max_cost_usd'])),
            'time_remaining':max(0,1-((time.time()-self.state['started']-getattr(self.providers,'moderation_wait',0.0)))/self.manifest['repair_budget']['max_seconds'])}
        if candidate_policy:
            selection_state.update(iteration=len(self.state.get('attempts', [])),
                                   generation_attempt=number, iteration_unit='evaluated candidates')
        if dynamic:
            workers = {worker['id']: worker for worker in self.manifest['workers']}
            used_high_routes = []
            for attempt in self.state.get('progress_history', []):
                worker = workers.get(attempt.get('worker_id'), {})
                if worker.get('reasoning_effort') not in ('high', 'xhigh', 'max'):
                    continue
                wire_level = attempt.get('wire_level')
                public_level = (wire_to_public(wire_level)
                                if four_policy(self.manifest.get('intervention_version'))
                                else wire_level)
                route = {'policy': f'P{public_level}', 'model': worker.get('model')}
                if route not in used_high_routes:
                    used_high_routes.append(route)
            selection_state.update(
                lighthouse=audit['lighthouse'], ibm=audit.get('ibm'), ibm_score=audit.get('ibm_score'),
                candidates_remaining=max(0, self.manifest['max_iterations'] - len(self.state.get('attempts', []))),
                blocked_actions=list(self.state.get('blocked_actions', [])),
                used_high_routes=used_high_routes,
                regeneration_required=bool(self.state.get('regeneration_required')),
                regeneration_fits=self.regeneration_size()['fits'],
                measured_feedback=self.dynamic_selection_feedback(),
            )
        key=self.rid+'-decision-'+str(number-1)
        if first_recovered_iteration and getattr(self, 'config', {}).get('reopen_stopped_decision_id'):
            from .execution_recovery import reopened_decision_key
            key = reopened_decision_key(self.store, self.cid, self.rid, number - 1,
                                       revision, self.config['reopen_stopped_decision_id'])
        policy=self.store.get(self.state['policy_id']) if self.state['policy_id'] else None
        from remediation_interventions import VERSION as CURRENT_INTERVENTIONS
        progress_feedback=self.manifest.get('refinement_policy')=='budget-only-progress'
        bounded_feedback=self.manifest.get('refinement_policy') in ('bounded-feedback','budget-only-progress')
        if (progress_feedback and not dynamic and number>1 and not first_recovered_iteration
                and (not candidate_policy or self.state.get('attempts') and not correcting_proposal(self.state))):
            from .progress_continuation import choose
            review=self.perform('decision-specialist', lambda: choose(self.store,self.providers,self.rid,self.rid+'-progress-'+str(number-1),self.manifest['decision_model'],self.state.get('progress_history',[]),
                {'targets':self.manifest['targets'],'targets_enabled':self.manifest.get('targets_enabled', True),'stop_at_perfect_audit':self.manifest.get('stop_at_perfect_audit', False),'stop_at_targets':self.manifest.get('stop_at_targets', False),'attempt_limit':self.manifest.get('attempt_limit'),'iteration_reference':self.manifest['max_iterations'],'seconds_reference':self.manifest['repair_budget']['max_seconds'],'elapsed_seconds':(time.time()-self.state['started']-getattr(self.providers,'moderation_wait',0.0)),
                 'spent_usd':self.costs()['cost_usd'],'run_limit_usd':self.manifest['campaign_cost_limit'],
                 'iteration':len(self.state.get('attempts', [])) if candidate_policy else number-1,
                 **({'iteration_unit':'evaluated candidates','candidate_limit':self.manifest['max_iterations'],
                     'generation_attempt':number-1} if candidate_policy else {})},self.state.get('last_candidate_report',{})),
                ('measured_trajectory', 'remaining_findings', 'budget'))
            self.state['progress_continuation_id']=review['id'];self.persist()
            if review['data']['action']=='stop':
                readable={'nothing_measurable_left':'Nothing measurable left to repair (Axe 0, Lighthouse 100, no IBM violations)',
                          'three_candidates_without_improvement':'Three consecutive candidates did not improve the best result'}
                self.state['stop_reason_override'] = readable.get(review['data']['reason'], review['data']['reason'])
                self.persist()
                return None,None
        if number>1 and not bounded_feedback and self.manifest.get('intervention_version')==CURRENT_INTERVENTIONS and self.state.get('last_candidate_report') and not self.config['single_shot'] and self.manifest.get('decision_model'):
            from .refinement_decisions import choose
            review=choose(self.store,self.providers,self.rid,self.rid+'-refinement-'+str(number-1),self.manifest['decision_model'],self.state.get('last_candidate_report',{}))
            self.state['refinement_action']=review['data']['action'];self.state['refinement_decision_id']=review['id'];self.persist()
            if review['data']['action']=='stop':
                self.decision=once(self.store,'decision',{'run_id':self.rid,'iteration':number-1,'selector':'refinement-decisions','selected':'stop','available':['stop'],'refinement_decision_id':review['id'],'profile':context},self.cid,key)
                return None,None
        report=self.state.get('last_candidate_report')or{}
        if dynamic and number>1 and report.get('retained'):
            from .progress_continuation import completed_objective
            from .dynamic_objectives import remaining_context
            if (completed_objective(report, self.manifest['targets'],
                                    allow_minor_visual=contextual_dynamic)
                    and not (contextual_dynamic and remaining_context(self.dynamic_selection_feedback()))):
                self.state['stop_reason_override']='Measured objectives met without remaining actionable findings'
                self.persist()
                return None,None
        pending_review_findings=bool(report.get('functional_reasons') or report.get('visual_impact')=='material')
        repairable_branch=(contextual_dynamic or progress_feedback or bounded_feedback and pending_review_findings or self.manifest.get('intervention_version')==CURRENT_INTERVENTIONS
                           and (self.state.get('refinement_action')=='repair_known_destinations' or
                                incumbent.get('original') and
                                (bool(self.state.get('branch'))and self.state['stagnant']<2 or
                                 self.state.get('refinement_action')=='continue_local_refinement')))
        if number>1 and incumbent['distance']==0 and incumbent['technical']=='passed' and not self.config['single_shot'] and not repairable_branch:
            self.decision=once(self.store,'decision',{'run_id':self.rid,'iteration':number-1,
                'selector':'deterministic-target-stop','available':['stop'],'selected':'stop',
                'profile':context,'policy_version':self.state['policy_id']},self.cid,key)
            return None,None
        recorded=existing(self.store,key)
        choice=recorded['data'] if recorded else select(self.providers,self.rid,key+':selector',self.manifest,
            self.condition,context,selection_state,policy)
        action=choice['selected']
        if action=='stop':
            self.decision=recorded or self.store.append('decision',choice|{'run_id':self.rid,'iteration':number-1},self.cid,key)
            self.state['stop_reason_override'] = choice.get('stop_reason') or 'No supported useful route remains within the recorded permissions and limits'
            self.persist()
            return None,None
        level,ident=action.split(':',1)
        self.worker=next(w for w in self.manifest['workers'] if w['id']==ident)
        self.level=(public_to_wire(int(level[1:]))
                    if dynamic and four_policy(self.manifest.get('intervention_version'))
                    else int(level[1:]))
        self.attempt_id=self.rid+'-attempt-'+str(number-1)
        # Every regeneration chosen under the requirement counts, measured,
        # invalid or unchanged alike, so the requirement cannot loop on unproductive proposals.
        if self.level>=4 and self.state.get('regeneration_required') and not recorded:
            self.state['required_regenerations']=self.state.get('required_regenerations',0)+1
            if self.state['required_regenerations']>=self.regeneration_limit():
                self.state.pop('regeneration_required',None)
        # The global incumbent remains the rollback/reward baseline. A matching
        # regenerated branch owns its own measured refinement and RAG context.
        parent=incumbent;branch=self.state.get('branch')
        if self.level>=4 and branch and (branch['level'],branch['worker_id'])==(self.level,self.worker['id']):
            parent=branch
        # A patch applied to a regenerated incumbent inherits its new
        # layout, so verification must judge it as a regenerated page, not as a patch of the
        # original (whose organization regeneration changed on purpose).
        self.regenerated_lineage=self.level>=4 or bool(parent.get('regenerated_lineage'))
        if contextual_dynamic:
            self.generation_contextual_evidence = self.contextual_evidence_for(parent['audit_id'])
        audit=self.store.get(parent['audit_id'])['data']
        repair_context=profile(self.store.read_blob(parent['source_id']).decode(),audit,self.url) | {k:self.config[k] for k in ('category','category_source')}
        if not self.config['rag_enabled']:
            self.examples=[]; self.retrieval=once(self.store,'retrieval',{'query':'','method':'zero-shot' if self.config['single_shot'] else 'explicit-off',
                'injected':[],'retrieved':[],'candidates':[],'corpus_id':self.manifest['corpus_id'],'run_id':self.rid,'iteration':number-1},self.cid,self.rid+'-rag-'+str(number-1))
        else:
            self.examples,self.retrieval=self.engine.retrieve(self.providers,self.manifest,self.condition,self.rid,number-1,repair_context,audit)
        self.decision=recorded or self.store.append('decision',choice|{'run_id':self.rid,'iteration':number-1,
            'retrieval_id':self.retrieval['id'],'repair_parent_audit_id':parent['audit_id']},self.cid,key)
        from .dynamic_objectives import scoped_evidence_enabled, repair_work
        if contextual_dynamic and scoped_evidence_enabled(self.manifest):
            from ibm_metrics import repair_failures
            measured = audit | {'patch_failures': repair_failures(audit, self.manifest['targets'])}
            self.generation_work = repair_work(self.generation_contextual_evidence, measured,
                self.decision['data'].get('repair_stage'),
                version=self.manifest['adaptive_evidence_version'],
                editable_source=self.store.read_blob(parent['source_id']).decode())
        self.before={'distance':incumbent['distance'],'preserved_success':incumbent['distance']==0 and incumbent['technical']=='passed'}
        self.attempt_started=time.time()
        return self.level,self.worker

    def bind(self, runtime):
        self.task_runtime = runtime
        from remediation_tool_registry import ToolContract
        for name,handler in (('retrieve_accessibility_evidence',self.retrieve),('evaluate_candidate',self.evaluate)):
            contract,_=runtime.tools._tools[name]
            runtime.tools._tools[name]=(ToolContract(name,VERSION,contract.description,contract.required_inputs,contract.output_type,contract.deterministic),handler)

    def perform(self, role, handler, input_keys=()):
        runtime = getattr(self, 'task_runtime', None)
        return runtime.perform(role, handler, input_keys) if runtime else handler()

    def paid_call_identity(self, completed=False):
        if completed:
            row = getattr(self.providers, 'last_call', None) or {}
            return row.get('id') if row.get('campaign') == self.cid and row.get('run') == self.rid else None
        key = self.attempt_id + ':call:' + str(self.call_index)
        row = next((row for row in self.providers.ledger.rows(self.cid, self.rid)
                    if row['logical_key'] == key), None)
        return row['id'] if row else None

    def resume_saved_diagnosis(self, document=None, axe=None):
        """Read owned advice receipts and ground any findings in the current document."""
        if not getattr(self, 'execution_revision', None):
            return None
        key = self.attempt_id + ':call:' + str(self.call_index)
        call = next((row for row in self.providers.ledger.rows(self.cid, self.rid)
                     if row['logical_key'] == key and row['status'] == 'received'
                     and row['cost_status'] not in ('unknown', 'estimated', 'reserved')), None)
        if not call or not call.get('response_id'):
            return None
        from .contracts import digest
        request = self.store.get(call['request_id'])['data']['request']
        if digest(request) != call['request_hash']:
            raise ContractError('Saved advisory request checksum differs')
        content = request['messages'][0]['content']
        prompt = content if isinstance(content, str) else content[0]['text']
        if not prompt.startswith('You are the accessibility diagnosis agent BEFORE localized patch generation.'):
            return None
        response = json.loads(self.store.read_blob(call['response_id']))
        choice = (response.get('choices') or [{}])[0]
        message = choice.get('message') or {}
        raw = None
        findings = []
        if message.get('refusal') or choice.get('finish_reason') == 'content_filter':
            return None
        if choice.get('finish_reason') == 'length' and not message.get('content'):
            reason = 'Previously paid diagnosis has no completion text. No finding is reused and no model is called.'
        elif document is not None and isinstance(message.get('content'), str) and message['content'].strip():
            from remediation_diagnosis import grounded_diagnosis
            try:
                grounded = grounded_diagnosis(json.loads(message['content']), document, axe or [])
            except (ValueError, TypeError):
                return None
            raw = message['content']
            findings = grounded['findings']
            reason = 'Previously received advice grounded again in the current document; no new model call.'
        else:
            return None
        self.call_index += 1
        self._advisory_completion_exhausted = True
        once(self.store, 'advisory_receipt_reused' if raw is not None else 'advisory_output_unavailable', {'run_id':self.rid, 'call_id':call['id'],
             'request_id':call['request_id'], 'response_id':call['response_id'],
             'execution_revision_id':self.execution_revision['id'], 'findings':findings,
             'document_sha256':hashlib.sha256(document.encode()).hexdigest() if document is not None else None, 'reason':reason},
             self.cid, key + ('-advisory-reused' if raw is not None else '-advisory-unavailable'))
        return (raw, call['input_tokens'] or 0, call['output_tokens'] or 0,
                call['cost'] or 0, call['elapsed'] or 0, response.get('model') or self.worker['model'])

    def replay_output_limit(self, requested):
        """Keep the allowance of an existing paid call; new calls use the new limit."""
        key = self.attempt_id + ':call:' + str(self.call_index)
        saved = next((row for row in self.providers.ledger.rows(self.cid, self.rid)
                      if row['logical_key'] == key), None)
        if not saved:
            return requested
        body = self.store.get(saved['request_id'])['data']['request']
        return body.get('max_tokens', requested)

    def _worker_retry_permitted(self, failed_call, key):
        if not failed_call or not getattr(self, 'execution_revision', None):
            return False
        authorization = existing(self.store, 'call-retry-' + failed_call['id'])
        if (not authorization or authorization['kind'] != 'call_retry_authorization'
                or authorization['campaign'] != self.cid
                or authorization['data'].get('run') != self.rid
                or authorization['data'].get('request_hash') != failed_call['request_hash']
                or failed_call['cost_status'] != 'reconciled'
                or not self.providers.ledger.retryable_failure(failed_call)):
            return False
        # Dispatch validates the reconciliation and byte-identical request again.
        if key == failed_call['logical_key']:
            return True
        retried = next((row for row in self.providers.ledger.rows(self.cid, self.rid)
                        if row['logical_key'] == authorization['data']['retry_key']), None)
        if (not retried or retried['status'] != 'received'
                or retried['cost_status'] not in ('provider_reported', 'reconciled', 'local')
                or retried['request_hash'] != failed_call['request_hash']
                or not retried.get('response_id')):
            return False
        payload = json.loads(self.store.read_blob(retried['response_id']))
        choice = (payload.get('choices') or [{}])[0]
        message = choice.get('message') or {}
        return (choice.get('finish_reason') == 'stop' and not message.get('refusal')
                and isinstance(message.get('content'), str) and bool(message['content'].strip()))

    def transport(self, body):
        from .prompt_policy import shared_strategy_prompt
        shared_prompt = shared_strategy_prompt(self.manifest)
        role = getattr(getattr(self, 'task_runtime', None), 'active_task_name', None)
        prior_failure = existing(self.store, self.rid + '-worker-output-failure')
        if prior_failure and not getattr(self, '_advisory_completion_exhausted', False):
            key = self.attempt_id + ':call:' + str(self.call_index)
            failed_call = next((row for row in self.providers.ledger.rows(self.cid, self.rid)
                                if row['id'] == prior_failure['data']['call_id']), None)
            diagnostic_replay = (role == 'repair-diagnostician'
                and prior_failure['data']['finish_reason'] == 'length'
                and not prior_failure['data']['refused']
                and failed_call and failed_call['logical_key'] == key)
            cached = next((row for row in self.providers.ledger.rows(self.cid, self.rid)
                           if row['logical_key'] == key and row['status'] == 'received'
                           and row['cost_status'] not in ('unknown', 'reserved', 'estimated')), None)
            successful_replay = False
            if cached and cached.get('response_id'):
                saved_response = json.loads(self.store.read_blob(cached['response_id']))
                saved_choice = (saved_response.get('choices') or [{}])[0]
                saved_message = saved_choice.get('message') or {}
                successful_replay = (saved_choice.get('finish_reason') not in ('length', 'content_filter')
                    and not saved_message.get('refusal')
                    and isinstance(saved_message.get('content'), str)
                    and bool(saved_message['content'].strip()))
            if (not diagnostic_replay and not successful_replay
                    and not self._worker_retry_permitted(failed_call, key)):
                raise ContractError('Checkpointed incomplete worker output; no automatic continuation')
        if body['model']!=self.worker['model']:
            raise ContractError('A restored agent attempted an unfrozen worker substitution')
        body=dict(body,provider={'allow_fallbacks':False,'require_parameters':True},stream=False)
        body['max_tokens']=min(body['max_tokens'],self.manifest['repair_budget']['max_output_tokens'])
        key=self.attempt_id+':call:'+str(self.call_index);self.call_index+=1
        failure_key = key + '-worker-output-failure'
        focus=getattr(self,'decision',{}).get('data',{}).get('repair_focus')
        if focus and not self.config['single_shot'] and not shared_prompt:
            body['messages']=[*body.get('messages',[]),{'role':'system','content':
                'Decisions advisory repair focus: '+focus+'. Ground repairs in the measured findings and retain protected content/controls. This does not override strategy, tools or limits.'}]
        from .iteration_policy import counts_candidates
        if counts_candidates(self.manifest) and not self.config['single_shot']:
            body['messages'] = [*body.get('messages', []), {'role':'system', 'content':
                'Only changed, evaluated candidates count toward the configured candidate limit. '
                'Invalid, empty and unchanged proposals do not count. Correct them using the current '
                'validation feedback while time and authorized money remain. No permission or budget '
                'can be expanded. This is generation attempt '+str(self.number)+'.'}]
        elif self.manifest.get('refinement_policy')=='budget-only-progress' and not self.config['single_shot']:
            body['messages']=[*body.get('messages',[]),{'role':'system','content':
                'The time reference is flexible within the frozen attempt cap and monetary limits. This is iteration '+str(self.number)+'. Continue the fixed intervention with concise repairs grounded in the latest measured feedback. Preserve valid work and correct regressions. Do not change the strategy or model. Empty decorative broken pixels may be removed only by the validated remove_decorative_image operation.'}]
        from remediation_interventions import VERSION as CURRENT_INTERVENTIONS
        if self.condition.get('level') == 6 and not self.config.get('single_shot') and not shared_prompt:
            from .dynamic_objectives import corrective_messages, work_messages
            work = getattr(self, 'generation_work', None)
            body['messages'] = [*body.get('messages', []),
                *(work_messages(work, role) if work is not None else
                  corrective_messages(getattr(self, 'generation_contextual_evidence', None)))]
        if self.manifest.get('intervention_version')==CURRENT_INTERVENTIONS and not self.config.get('single_shot') and self.number>1:
            from .candidate_repair_context import messages as candidate_repair_messages
            body['messages']=[*body.get('messages',[]),*candidate_repair_messages(self.state.get('last_candidate_report'))]
        from .source_bound_repair import CURRENT_VERSION as ROLE_BOUND_VERSION, component_output_format
        from .repair_style_evidence import VERSION as STYLE_EVIDENCE_VERSION
        # Runs without an evidence version had no typed plan: after feedback about operations the planner
        # answered with operations twice in a row, and the run ended (bookingcenter.com, whatsapp.net).
        if (self.manifest.get('adaptive_evidence_version') in (None, ROLE_BOUND_VERSION, STYLE_EVIDENCE_VERSION)
                and role == 'component-planner' and self.level == 3
                and 'response_format' in self.worker.get('supported_parameters', [])):
            body['response_format'] = component_output_format()
        response=self.providers.dispatch(self.rid,'repair',key,self.worker,body,
            self.settings['openrouter_base_url'].rstrip('/')+'/chat/completions',self.settings.get('openrouter_api_key'))
        dispatched = getattr(self.providers, 'last_call', None)
        row=next(c for c in self.providers.ledger.rows(self.cid,self.rid)
                 if (c['id']==dispatched['id'] if isinstance(dispatched, dict)
                     else c['logical_key']==key))
        choice = (response.get('choices') or [{}])[0]
        message = choice.get('message') or {}
        content = message.get('content')
        if self.config.get('single_shot'):
            # The original provider response/usage is already durable. Length,
            # refusal and empty text are observations, never regeneration cues.
            return (content if isinstance(content, str) else message.get('refusal') or '',
                    row['input_tokens'] or 0, row['output_tokens'] or 0,
                    row['cost'] or 0, row['elapsed'] or 0, response['model'])
        if (choice.get('finish_reason') in ('length', 'content_filter') or message.get('refusal')
                or not isinstance(content, str) or not content.strip()):
            once(self.store, 'worker_output_failure', {'run_id': self.rid, 'call_id': row['id'],
                'response_id': row['response_id'], 'finish_reason': choice.get('finish_reason'),
                'refused': bool(message.get('refusal')), 'content_present': bool(content),
                'transport_version': VERSION}, self.cid, failure_key)
            once(self.store, 'worker_output_failure', {'run_id': self.rid, 'call_id': row['id'],
                'response_id': row['response_id'], 'finish_reason': choice.get('finish_reason'),
                'refused': bool(message.get('refusal')), 'content_present': bool(content),
                'transport_version': VERSION}, self.cid, self.rid + '-worker-output-failure')
            if role == 'repair-diagnostician' and choice.get('finish_reason') == 'length' and not message.get('refusal'):
                self._advisory_completion_exhausted = True
            from .contracts import ModelOutputIncomplete
            reason = 'refused' if message.get('refusal') else choice.get('finish_reason') or 'missing_text'
            raise ModelOutputIncomplete(reason, (row['input_tokens'] or 0, row['output_tokens'] or 0,
                row['cost'] or 0, row['elapsed'] or 0, response.get('model') or self.worker['model']),
                call_id=row['id'], response_id=row['response_id'])
        return content,row['input_tokens'] or 0,row['output_tokens'] or 0,row['cost'] or 0,row['elapsed'] or 0,response['model']

    def retrieve(self, **kwargs):
        return self.examples

    def with_image_descriptions(self, context, findings, document, base_url):
        """Add what unnamed images show, so their alternatives can be written from evidence."""
        from .image_descriptions import describe_unnamed
        value=describe_unnamed(self.store,self.providers,self.rid,self.capture,findings,document,base_url)
        return json.dumps({**json.loads(context),'image_descriptions':value},ensure_ascii=False) if value else context

    def worker_contextual_evidence(self):
        """Localize only this proposal's work; complete measurements stay in state."""
        from .prompt_policy import shared_strategy_prompt
        if shared_strategy_prompt(getattr(self, 'manifest', {})):
            return None
        work = getattr(self, 'generation_work', None)
        if work is not None:
            active = work['active_contextual_evidence']
            return active if active.get('failed_opportunities') or active.get('unresolved_prior_findings') else None
        return getattr(self, 'generation_contextual_evidence', None)

    def evaluate(self, request_payload):
        path=Path('/datasets/remediations')/str(self.sql_run['id'])/Path(request_payload['urls'][0]).name
        source=path.read_text()
        ident=self.attempt_id+'-audit'
        self.audit_record=existing(self.store,ident)
        if self.audit_record:
            from .loop_checkpoint import validate_audit_source
            validate_audit_source(self.audit_record, source, self.manifest.get('source_repeatability_required', False))
        else:
            # Candidates only: runs of one page share the measurement of the original.
            sizes=self.manifest.get('candidate_image_sizes')
            self.audit_record=self.environment.audit(self.capture,source,self.cid,ident,
                dict(self.manifest['evaluator'],image_sizes=sizes) if sizes else self.manifest['evaluator'])
        self.patch_persistence=self.measure_patch_persistence()
        self.unreachable=self.measure_unreachable(source)
        from remediation_interventions import VERSION as CURRENT_INTERVENTIONS, PRESERVATION_VERSION, four_policy
        current=self.manifest.get('intervention_version')==CURRENT_INTERVENTIONS
        if current:
            from .candidate_admission import evaluate
            replay=evaluate(self.store,self.capture,self.audit_record,source,self.url,self.cid,self.attempt_id+'-candidate-usability',reference_source=self.original,reference_audit=self.baseline)
            self.functional=self.functional_regression(replay)
            self.candidate_taxonomy=None
            rejected=[] if self.config['single_shot'] else self.rejected_before_census()
            if rejected:
                self.candidate_taxonomy={'status':'skipped','reason':'Already rejected by '+', '.join(rejected)}
            elif self.manifest.get('accessibility_review')=='off':
                self.candidate_taxonomy={'status':'skipped','reason':REVIEW_OFF}
            elif not self.config['single_shot']:
                from accessibility_taxonomy.assessment import measure_pair
                self.candidate_taxonomy = self.perform('contextual-assessor', lambda:
                    measure_pair(self.store,self.providers,self.rid,self.baseline,
                        self.audit_record,self.url,self.manifest.get('decision_model'),self.capture),
                    ('candidate_audit', 'reference_audit', 'taxonomy'))
                if self.candidate_taxonomy.get('status')!='completed':
                    raise MeasurementIncomplete('Candidate taxonomy must finish before selection: '+ '; '.join(self.candidate_taxonomy.get('errors',[])))
                if self.condition.get('level') == 6:
                    from accessibility_taxonomy.consistency import record, attach
                    prior = (getattr(self, 'generation_contextual_evidence', None)
                             or self.state.get('current_contextual_evidence') or {})
                    review = record(self.store, self.cid, prior.get('assessment_id'), self.candidate_taxonomy)
                    attach(self.state, review)
        else:
            self.functional=None
            replay=self.environment.replay_check(self.capture,source,self.cid,self.attempt_id+'-replay',self.audit_record)
        self.verification = self.perform('visual-reviewer', lambda:
            verify(self.store,self.providers,self.rid,self.attempt_id+'-verification',self.capture,self.audit_record,replay,self.manifest['capture_verifier'],candidate=True,category='generated' if getattr(self,'regenerated_lineage',self.level>=4) else 'patched',original_audit=self.baseline,structure_first=self.manifest.get('intervention_version')==PRESERVATION_VERSION,candidate_local=current,reference_source=self.original if current else None,interface_check=self.manifest.get('interface_verification')!='off'),
            ('candidate_capture', 'candidate_audit', 'local_checks'))
        if (current and self.verification['data'].get('response_contract_error')
                and not self.config['single_shot']
                and self.manifest.get('candidate_review_mode', 'gate') != 'diagnostic-only'):
            raise MeasurementIncomplete('Visual review response contract failed; repair generation must not repeat to compensate for an instrument error. Evidence: '+self.verification['id'])
        self.preservation=preserved(self.original,source,self.url,structure_first=four_policy(self.manifest.get('intervention_version')),image_asset_equivalence=current)
        self.assessment=assess(self.audit_record['data'],self.preservation,self.verification['data'],self.baseline['data'],fidelity_required=not current,usability=replay['data'] if current else None,review_mode=self.manifest.get('candidate_review_mode','gate'))
        if current and not self.config['single_shot']:
            from remediation_selection import improvement_evidence
            self.improvement=improvement_evidence(self.baseline['data']['axe'],self.baseline['data']['lighthouse'],self.audit_record['data']['axe'],self.audit_record['data']['lighthouse'],self.candidate_taxonomy,original_ibm=self.baseline['data'].get('ibm'),ibm=self.audit_record['data'].get('ibm'))
            # A count cannot improve at the cost of unreadable text.
            from .legibility import regression as legibility_regression
            lost=legibility_regression(self.audit_record['data'])
            if lost:
                self.improvement['regressions'].append(lost);self.improvement['non_regressive']=False
            from .destination_repairs import cases
            from .candidate_repair_context import functional_evidence
            self.state['last_candidate_report']={'candidate_audit_id':self.audit_record['id'],'original':{'axe':self.baseline['data']['axe'],'lighthouse':self.baseline['data']['lighthouse'],'ibm':self.baseline['data'].get('ibm')},
                'candidate':{'axe':self.audit_record['data']['axe'],'lighthouse':self.audit_record['data']['lighthouse'],'ibm':self.audit_record['data'].get('ibm'),'ibm_score':self.audit_record['data'].get('ibm_score')},
                'remaining_lighthouse_failures': self.audit_record['data'].get('lighthouse_failures', []),
                'remaining_taxonomy_failures':{
                    category: values.get('failed', 0)
                    for category, values in self.candidate_taxonomy.get('retained', {}).get('categories', {}).items()
                },
                'taxonomy_coverage': {
                    category: values.get('coverage')
                    for category, values in self.candidate_taxonomy.get('retained', {}).get('categories', {}).items()
                },
                'improvement':self.improvement,'functional_evidence':functional_evidence(self.audit_record,replay['data']),'functional_regressions':getattr(self,'functional',None),
                # The next attempt must see why the candidate was rejected against
                # the original (taobao's refinement read "passes its functional checks" after keyboard_reach_loss).
                'functional_status':('rejected' if (getattr(self,'functional',None) or {}).get('status')=='rejected' else replay['data']['status']),
                'functional_reasons':list(dict.fromkeys([*replay['data']['reasons'],*((getattr(self,'functional',None) or {}).get('reasons') or [])])),
                **self.keyboard_restoration(),
                'visual_status':self.verification['data']['status'],'visual_reason':self.verification['data']['rationale'],
                'visual_impact':self.verification['data'].get('impact'),'visual_blocking_confidence':self.verification['data'].get('blocking_confidence'),
                'visual_warnings':self.verification['data'].get('warnings',[]),
                'destination_repairs':cases(self.original,source,self.url,replay['data']['metrics'].get('unverified_destinations',[]))if self.level>=4 else[],
                'assigned_wire_level':self.level,'worker_id':self.worker['id']if getattr(self,'worker',None)else None}
            if self.condition.get('level') == 6 and self.candidate_taxonomy.get('status') == 'completed':
                from .dynamic_objectives import corrective_evidence
                evidence = corrective_evidence(self.store, self.candidate_taxonomy)
                self.state['last_candidate_report']['unresolved_prior_finding_count'] = evidence['unresolved_prior_finding_count']
        from .audit_files import readable_raw_result
        return readable_raw_result(self.store, self.audit_record)

    def keyboard_restoration(self):
        """Keyboard inventory of the original and the stops this candidate lost."""
        from .functional_regression import _keyboard, inventory
        from .candidate_repair_context import missing_keyboard_stops
        original = _keyboard(((self.baseline or {}).get('data', {}).get('raw_result') or {}).get('transport'))
        result = {'keyboard_inventory': inventory(original.get('reached', []), original.get('destinations'), original.get('nested'))} if original else {}
        lost = ((getattr(self, 'functional', None) or {}).get('details') or {}).get('keyboard') or {}
        if isinstance(lost, dict) and lost.get('unreached'):
            result['missing_keyboard_stops'] = missing_keyboard_stops(lost['unreached'], self.original, self.url)
        return result

    def rejected_before_census(self):
        """Measurements that already exclude this candidate, so its contextual census is not paid.

        The census cannot readmit a candidate; on purplant.es it took 174 s of
        the 900 s. A regeneration that is refined later is measured then, by load_evidence."""
        from remediation_selection import improvement_evidence
        from .legibility import regression
        before,after=self.baseline['data'],self.audit_record['data']
        worse=improvement_evidence(before['axe'],before['lighthouse'],after['axe'],after['lighthouse'],
                                   original_ibm=before.get('ibm'),ibm=after.get('ibm'))['regressions']
        found=[item['metric'] for item in worse]
        if regression(after):
            found.append('Text legibility')
        if os.environ.get('REMEDIATION_SAFEGUARDS','1')=='1' and (getattr(self,'functional',None) or {}).get('status')=='rejected':
            found.append('functional regression')
        return found

    def functional_regression(self, replay):
        """Defects the candidate introduces relative to every replay of the original."""
        ident=self.attempt_id+'-functional'
        found=existing(self.store,ident)
        if found:
            return found['data']
        from .candidate_admission import check
        from .functional_regression import evaluate as functional
        transport=lambda record:((record or {}).get('data',{}).get('raw_result') or {}).get('transport')
        originals=[transport(self.baseline)]
        repeated=getattr(self,'source_repeatability',None)
        for audit_id in ((repeated or {}).get('data') or {}).get('audit_ids',[]):
            if audit_id!=self.baseline['id']:
                try:originals.append(transport(self.store.get(audit_id)))
                except KeyError:pass
        original_check=check(self.original,(transport(self.baseline) or {}).get('visible'),self.url,self.original)
        result=functional(originals,transport(self.audit_record),original_check,replay['data'],self.original,self.url)
        return self.store.append('functional_regression',result|{'audit_id':self.audit_record['id'],'baseline_id':self.baseline['id']},self.cid,ident)['data']

    def outcome(self, candidate, retained):
        if retained and self.assessment['status']!='passed' and not self.config['single_shot']:
            raise ContractError('A failed or unverified candidate cannot become the retained result')
        audit=self.audit_record['data']; d=distance(audit['axe'],audit['lighthouse'],self.manifest['targets'],audit.get('ibm'),audit.get('ibm_score'))
        if self.manifest.get('refinement_policy')=='budget-only-progress':
            from .progress_continuation import append
            from ibm_metrics import criterion as ibm_criterion
            costs = self.costs()
            self.state['progress_history']=append(self.state.get('progress_history',[]),self.baseline['data'],
                {'iteration':self.number,'audit_id':self.audit_record['id'],'axe':audit['axe'],'ibm':audit.get('ibm'),'ibm_score':audit.get('ibm_score'),'ibm_target':ibm_criterion(self.manifest['targets']),'ibm_status_target':self.manifest['targets'].get('min_ibm_score') is not None,'lighthouse':audit['lighthouse'],'source_words_retained_percent':self.preservation.get('retention',{}).get('text_percent'),
                 'content_retention': {key:self.preservation.get('retention',{}).get(key)
                                       for key in ('text_percent','links_percent','images_percent')},
                 'wire_level':self.level,'worker_id':self.worker['id'],
                 'policy': ('P'+str(wire_to_public(self.level))
                            if self.condition['level']==6 and four_policy(self.manifest.get('intervention_version'))
                            else None),
                 'retained':retained,'cumulative_cost_usd':costs['cost_usd'],
                 'cumulative_input_tokens':costs['input_tokens'],
                 'cumulative_output_tokens':costs['output_tokens']})
            if self.condition.get('level') == 6 and four_policy(self.manifest.get('intervention_version')):
                from .dynamic_objectives import contextual_gain, taxonomy_view
                current = self.state['progress_history'][-1]
                current.update(taxonomy_view((self.candidate_taxonomy or {}).get('retained', {}).get('categories', {})))
                # Absent when the candidate was rejected before its census: not comparable, not zero.
                current['unresolved_prior_finding_count'] = self.state['last_candidate_report'].get('unresolved_prior_finding_count')
                previous = (self.state['progress_history'][-2] if len(self.state['progress_history']) > 1
                            else taxonomy_view((self.candidate_taxonomy or {}).get('original', {}).get('categories', {})))
                if current['direction'] == 'tie' and contextual_gain(previous, current):
                    current['direction'] = 'improved'
                    current['progress_basis'] = 'contextual_failures_at_comparable_coverage'
        if self.condition['level']==6 and self.state.get('last_candidate_report'):
            report=self.state['last_candidate_report']
            report['retained']=retained
            report['content_retention']={key:self.preservation.get('retention',{}).get(key)
                                         for key in ('text_percent','links_percent','images_percent')}
            report['taxonomy_coverage']={category: values.get('coverage')
                for category,values in (self.candidate_taxonomy or {}).get('retained',{}).get('categories',{}).items()}
        blob=self.store.blob(candidate,'candidate_html',self.cid,'text/html')
        case=once(self.store,'technical_assessment',{'run_id':self.rid,'assessment':self.assessment,'audit_id':self.audit_record['id'],'verification_id':self.verification['id']},self.cid,self.attempt_id+'-case')
        once(self.store,'attempt',{'run_id':self.rid,'source_id':blob['id'],'audit_id':self.audit_record['id'],'decision_id':self.decision['id'],
            'retrieval_id':self.retrieval['id'],'before':self.before,'distance':d,'seconds':time.time()-self.attempt_started,
            'level':self.level,'worker_id':self.worker['id'],'retained':retained,'parent_audit_id':self.state['incumbent']['audit_id']},self.cid,self.attempt_id)
        if self.attempt_id not in self.state['attempts']:self.state['attempts'].append(self.attempt_id)
        self.state['unproductive_since_measured']=0;self.state['empty_patch_count']=0;self.state['noop_streak']=0
        if self.level>=4 and retained:
            # A rejected regeneration usually fails on one localized defect named in the
            # feedback (a broken image, an invented anchor, controls lost from the keyboard
            # order): the requirement holds until one is retained or the limit was tried.
            self.state.pop('regeneration_required',None)
        self.retire_patch_routes()
        if retained:
            self.state['incumbent']={'source_id':blob['id'],'audit_id':self.audit_record['id'],'case_id':case['id'],'distance':d,'original':False,
                                    'admissible':self.assessment['status']=='passed','technical':self.assessment['status'],
                                    'regenerated_lineage':getattr(self,'regenerated_lineage',self.level>=4),
                                    **({'retention_purpose':'observed-zero-shot-comparator'}if self.config['single_shot'] else{})}
            self.state['stagnant']=0
        else:self.state['stagnant']+=1
        # A measured, syntactically valid proposal can own refinement even when
        # content still needs repair. This does not promote it to the incumbent.
        refinable=(audit.get('status')=='completed' and
                   (self.manifest.get('intervention_version')=='two-patch-creative-regeneration-v2' or self.assessment.get('checks',{}).get('syntax_nonregression',{}).get('state')=='passed'))
        if self.level >= 4 and refinable:
            self.state['branch']={'worker_id':self.worker['id'],'level':self.level,
                                  'source_id':blob['id'],'audit_id':self.audit_record['id']}
        elif self.level < 4:
            self.state.pop('branch',None)
        self.state['last_evaluated_generation_attempt'] = self.number
        self.state['iteration']=self.number;self.persist()
        self.providers.completion_stage = None
        return {'version':VERSION,'level':self.level,'worker_id':self.worker['id'],'decision_id':self.decision['id'],
                'selection':self.decision['data'],'policy_id':self.state['policy_id'],'retrieval_id':self.retrieval['id'],
                'verification_id':self.verification['id'],'assessment':self.assessment,'retained':retained,
                **({'refinement_decision_id':self.state['refinement_decision_id']}if self.state.get('refinement_decision_id')else{}),
                **({'improvement':self.improvement,'candidate_taxonomy':self.candidate_taxonomy}if getattr(self,'candidate_taxonomy',None)is not None else{}),
                'consumption':self.costs(),'original_retained':self.state['incumbent']['original']}

    def costs(self):
        calls=self.providers.ledger.rows(self.cid,self.rid)
        return {'cost_usd':sum(c['cost'] or 0 for c in calls),'input_tokens':sum(c['input_tokens'] or 0 for c in calls),
            'output_tokens':sum(c['output_tokens'] or 0 for c in calls),'known':all(c['cost_status'] in ('provider_reported','reconciled','local') for c in calls),
            'call_ids':[c['id'] for c in calls]}

    def finish(self, stop_reason, measurement_failure=None):
        selected=self.state['incumbent'];audit=self.store.get(selected['audit_id'])['data']
        review_off=self.manifest.get('accessibility_review')=='off' and measurement_failure is None
        from accessibility_taxonomy.assessment import measure_pair
        from .run_stop import REASON, requested
        sql_run = getattr(self, 'sql_run', {})
        if sql_run.get('id') is not None and requested(self.store, sql_run['id']):
            stop_reason = REASON
        if stop_reason == REASON:
            taxonomy = {
                'status':'not_assessed','errors':[REASON],
                'baseline_audit_id':self.baseline['id'],'retained_audit_id':selected['audit_id']}
        elif measurement_failure is not None:
            taxonomy={'status':'not_assessed','errors':[str(measurement_failure)],
                      'baseline_audit_id':self.baseline['id'],'retained_audit_id':selected['audit_id']}
        elif review_off:
            taxonomy={'status':'not_assessed','errors':[REVIEW_OFF],
                      'baseline_audit_id':self.baseline['id'],'retained_audit_id':selected['audit_id']}
        else:
            try:
                taxonomy=measure_pair(self.store,self.providers,self.rid,self.baseline,
                    self.store.get(selected['audit_id']),self.url,self.manifest.get('decision_model'),self.capture)
            except UncertainCall as error:
                # Persist the candidate and incomplete measurement before closing SQL.
                # Unresolved consumption remains in the ledger and blocks new dispatch.
                taxonomy={'status':'not_assessed','errors':[str(error)],
                          'baseline_audit_id':self.baseline['id'],
                          'retained_audit_id':selected['audit_id']}
        from remediation_interventions import VERSION as CURRENT_INTERVENTIONS, four_policy
        costs=self.costs()
        current=self.manifest.get('intervention_version')==CURRENT_INTERVENTIONS
        fidelity=preserved(self.original,self.store.read_blob(selected['source_id']).decode(),self.url,structure_first=True,image_asset_equivalence=True) if current else None
        data={'run_id':self.rid,'page_id':self.page['id'],'condition_id':self.condition['id'],'repetition':0,'partition':self.manifest['partition'],
            'mode':self.manifest['mode'],'policy_id':self.state['policy_id'],'selected':selected,'axe':audit['axe'],'ibm':audit.get('ibm'),'ibm_score':audit.get('ibm_score'),'lighthouse':audit['lighthouse'],
            'taxonomy_measurement':taxonomy,'attempts':list(self.state['attempts']),'seconds':(time.time()-self.state['started']-getattr(self.providers,'moderation_wait',0.0)),
            'unmeasured_proposals':list(self.state.get('unmeasured_proposals', [])),
            'distance':selected['distance'],'preservation':selected['technical'],'evaluation_basis':BASIS,'semantic_preservation':'not_assessed',
            'preserved_success':selected['distance']==0 and selected['technical']=='passed','stop_reason':stop_reason,'costs':costs}
        if current:
            data.update(intervention_version=CURRENT_INTERVENTIONS,source_fidelity=fidelity,preservation=fidelity['status'],candidate_usability=selected['technical'],evaluation_basis='observable-candidate-usability-v1',admissible_success=selected['distance']==0 and selected['technical']=='passed',preserved_success=selected['distance']==0 and selected['technical']=='passed' and fidelity['status']=='passed')
            if self.manifest.get('candidate_review_mode')=='diagnostic-only':
                data.update(evaluation_basis='measured-candidate-diagnostic-review-v1',candidate_review_mode='diagnostic-only',refinement_policy=self.manifest.get('refinement_policy'),quality_reviews_enforced=False)
        if getattr(self,'config',{}).get('single_shot'):
            data.update(comparison_mode='zero-shot',output_policy='record-one-output-without-rejection-or-refinement',
                        output_admission=selected['technical'],evaluation_basis='observed-zero-shot-output; validation-reported')
        if self.state.get('evaluator_consistency_review'):
            data['measurement_consistency'] = self.state['evaluator_consistency_review']
        execution_revision = getattr(self, 'execution_revision', None)
        if execution_revision:
            from .execution_recovery import record_outcome
            data.update(execution_revision_id=execution_revision['id'],
                        generation_runtime_sha256=self.manifest['runtime_snapshot']['code_digest'])
            prior_calls = set(execution_revision['data']['prior_call_ids'])
            data['generation_runtime_by_call'] = {
                call['id']: (execution_revision['data'].get('prior_generation_runtime_by_call', {}).get(
                    call['id'], execution_revision['data']['previous_runtime']['code_digest'])
                    if call['id'] in prior_calls else data['generation_runtime_sha256'])
                for call in self.providers.ledger.rows(self.cid, self.rid)
                if ':call:' in call['logical_key']
            }
            result_record = record_outcome(self.store, execution_revision, data)
        else:
            result_record = once(self.store,'run_result',data,self.cid,self.rid+'-result')
        if taxonomy.get('status')!='completed' and stop_reason != REASON and not review_off:
            self.state['status']='failed';self.persist()
            raise MeasurementIncomplete('Complementary accessibility measurement is incomplete: '+ '; '.join(taxonomy.get('errors',[])))
        self.state['status']='stopped' if stop_reason == REASON else 'completed';self.persist()
        self.store.checkpoint(self.cid,{'status':'completed','stage':'analysis','pages':[self.page['id']],'runs':[self.rid]})
        return data
