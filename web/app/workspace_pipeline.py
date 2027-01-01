"""URL capture and remediation submissions with restart-safe run identities."""
import json
import re
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo
from werkzeug.datastructures import MultiDict
from database import get_connection

AXE_STANDARDS = ('wcag20a', 'wcag20aa', 'wcag21a', 'wcag21aa', 'wcag22a', 'wcag22aa')
from intervention_policies import POLICY_KEYS
from harness.contracts import public_url, number
from harness.store import Store
from remediation_interventions import VERSION
from remediation_model_choices import model_choice
from remediation_recipes import common_conditions
from settings import get_settings


TERMINAL = {'completed', 'failed', 'completed_with_warnings'}
FROZEN_SETTINGS = ('remediation_model_catalog_json', 'decision_model_catalog_json',
                   'generative_model_metadata_json', 'decisions_model_metadata_json',
                   'ollama_base_url', 'ollama_model', 'ollama_capabilities_json')
MAX_CAPTURE_NAME = 160
# URLs typed in one acquisition; larger studies use a Tranco sample.
MAX_ACQUISITION_URLS = 200


def acquisition_urls(text, limit=MAX_ACQUISITION_URLS):
    """Public HTTP(S) URLs, one per line, without duplicates or credentials."""
    urls = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if '://' not in line and re.match(r'^[a-zA-Z][a-zA-Z0-9+.-]*:', line):
            raise ValueError('Use HTTP(S) URLs without embedded credentials.')
        url = public_url(line if '://' in line else 'https://' + line)
        if url not in urls:
            urls.append(url)
    if not urls:
        raise ValueError('Enter at least one HTTP(S) URL.')
    if len(urls) > limit:
        raise ValueError(f'Use at most {limit} URLs per acquisition.')
    return urls


def insert_acquisition(cursor, title, urls, settings, reuse_cached_results, language, created, source_type='url'):
    """Queue one harness acquisition (live capture, Axe and Lighthouse)."""
    import projects
    from result_portability import evaluation_signature
    cursor.execute("""INSERT INTO experiments
        (title,urls,include_semantic,axe_standard,viewport,axe_include_best_practices,
         reuse_cached_results,evaluation_signature,experiment_origin,source_type,
         resource_policy,language,status,created_at,verify_acquisitions,verification_model,project_id,browser_identity)
        VALUES (%s,%s,0,%s,%s,%s,%s,%s,'evaluation',%s,'external',%s,'queued',%s,%s,%s,%s,%s)""",
        (title, '\n'.join(urls), settings['axe_standard'], settings.get('viewport','1920x1080'),
         settings.get('axe_include_best_practices')=='true',
         bool(reuse_cached_results),
         evaluation_signature(settings,settings['axe_standard'],settings.get('viewport','1920x1080'),settings.get('browser_identity') or ''), source_type, language, created,
         bool(settings.get('verify_acquisitions', True)), settings.get('verification_model') or None, projects.current(),
         settings.get('browser_identity') or ''))
    experiment_id = cursor.lastrowid
    if settings.get('keep_blocked_pages'):
        cursor.execute('UPDATE experiments SET acquisition_quality_policy=%s WHERE id=%s',
                       (json.dumps({'keep_blocked_pages': True}), experiment_id))
    return experiment_id


def submission_values(form, settings, available):
    capture_name = form.get('capture_name', '').strip()
    if len(capture_name) > MAX_CAPTURE_NAME:
        raise ValueError('Use an evaluation name of at most 160 characters.')
    urls = acquisition_urls(form.get('urls', ''))
    policy = form.get('strategy', 'P2')
    if policy not in POLICY_KEYS:
        raise ValueError('Choose a valid intervention strategy.')
    choice = model_choice(form.get('selected_model', ''), settings)
    cost = number(form.get('max_cost_usd'), 'Budget per URL', 0.001, 5)
    seconds = number(form.get('max_execution_seconds'), 'Time per URL', 30, 7200, True)
    iterations = number(form.get('max_iterations'), 'Maximum iterations', 1, 10, True)
    attempts = number(form.get('max_generation_attempts_per_candidate', 20),
                      'Attempts per candidate', 1, 1000, True)
    axe = number(form.get('max_axe', 5), 'Axe target', 0, 2147483647, True)
    lighthouse = number(form.get('min_lighthouse', 90), 'Lighthouse target', 0, 100, True)
    # IBM Equal Access is always an additional criterion and repair feedback.
    min_ibm_score = number(form.get('min_ibm_score') or 85, 'IBM status target', 0, 100, True)
    standard = form.get('axe_standard') or 'wcag22aa'
    if standard not in AXE_STANDARDS:
        raise ValueError('Choose a supported accessibility standard.')
    from harness.contracts import VIEWPORTS
    viewport = form.get('viewport') or '1920x1080'
    if viewport not in VIEWPORTS:
        raise ValueError('Choose a supported screen size.')
    corpus = form.get('harness_corpus')
    if corpus not in {row['id'] for row in available['corpora']}:
        raise ValueError('Select an available frozen ACT corpus.')
    verifier = form.get('harness_verifier')
    if verifier not in {row['id'] for row in available['verifiers']}:
        raise ValueError('Select an available capture verification model.')
    decisions = available.get('decisions') or []
    decision = form.get('harness_decision_model') or next((d['id'] for d in decisions if d.get('is_default')), None)
    if decisions and decision not in {row['id'] for row in decisions}:
        raise ValueError('Select an enabled decision model.')
    values = {'selected_model':choice['id'], 'preservation_level':str(max(0,int(policy[1:])-1)),
              'intervention_version':VERSION, 'run_limits_configured':'1',
              'harness_enabled':'1', 'harness_selector':'decisions',
              'max_cost_usd':str(cost), 'max_execution_seconds':str(seconds),
              'max_iterations':str(iterations), 'max_axe':str(axe),
              'max_generation_attempts_per_candidate':str(attempts),
              'min_lighthouse':str(lighthouse), 'harness_corpus':corpus,
              'harness_verifier':verifier, 'harness_decision_model':decision or '', 'execution_mode':'single_shot' if policy=='P0' else 'iterative',
              'act_grounding_configured':'1', 'act_grounding':'on' if form.get('act_grounding') else 'off',
              'verified_cache':'on' if form.get('verified_cache') else 'off',
              'rag_top_k':'4', 'harness_max_call_cost_usd':str(cost), 'intervention_policy':policy}
    values['min_ibm_score'] = str(min_ibm_score)
    # Targets are optional; without them the run improves within its limits.
    if form.get('use_targets') in ('on', '1', 'true'):
        values['use_targets'] = 'on'
    # Study options, off by default; absent from the submission unless chosen.
    for option in ('record_source_verdict', 'skip_accessibility_review', 'skip_interface_verification', 'use_captured_image_sizes'):
        if form.get(option) in ('on', '1', 'true'):
            values[option] = 'on'
    if policy == 'P5' and values.get('skip_accessibility_review'):
        raise ValueError('P5 chooses its policy from the accessibility review; keep it on or choose P1–P4')
    return {'urls':urls, 'capture_name':capture_name, 'strategy':policy, 'values':values,
            'axe_standard':standard, 'viewport':viewport,
            'reuse_cached_results':form.get('reuse_cached_results') == 'on',
            'settings':{key:settings.get(key,'') for key in FROZEN_SETTINGS}}


def enqueue(store, configuration, settings, language):
    ident = uuid.uuid4().hex
    values = configuration['values']
    total = round(len(configuration['urls']) * float(values['max_cost_usd']), 8)
    group = {'id':'workspace-'+ident, 'stage':'remediation', 'total_usd':total,
             'stage_limits':{'remediation':total}}
    values = dict(values, submission_id=ident, harness_study_id='workspace-'+ident,
                  harness_budget_json=json.dumps(group))
    created = datetime.now(ZoneInfo(settings['app_timezone'])).replace(tzinfo=None)
    conn = get_connection()
    cursor = conn.cursor()
    try:
        experiment_id = insert_acquisition(cursor, configuration.get('capture_name') or 'Evaluation '+ident[:8],
            configuration['urls'], dict(settings, axe_standard=configuration.get('axe_standard') or 'wcag22aa',
                 viewport=configuration.get('viewport') or '1920x1080'),
            configuration.get('reuse_cached_results',False), language, created,
            configuration.get('source_type','url'))
        store.append('url_submission', dict(configuration, values=values, experiment_id=experiment_id), ident=ident)
        store.checkpoint(ident, {'status':'queued', 'experiment_id':experiment_id, 'runs':[]})
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()
        conn.close()
    return ident


def advance(store, ident, settings):
    submission = store.get(ident)['data']
    state, revision = store.checkpoint(ident)
    if state.get('status') in TERMINAL:
        return False
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        cursor.execute('SELECT status FROM experiments WHERE id=%s', (submission['experiment_id'],))
        experiment = cursor.fetchone()
        if not experiment or experiment['status'] not in {'completed','failed'}:
            return False
        cursor.execute('SELECT * FROM experiment_results WHERE experiment_id=%s ORDER BY id', (submission['experiment_id'],))
        sources = cursor.fetchall()
    finally:
        cursor.close()
        conn.close()
    from remediation_submission import create_remediation
    frozen_settings = dict(settings, **submission['settings'])
    for source in sources:
        if source['status'] != 'completed':
            continue
        conn = get_connection()
        cursor = conn.cursor(dictionary=True)
        try:
            cursor.execute("SELECT id FROM remediation_runs WHERE source_result_id=%s AND JSON_UNQUOTE(JSON_EXTRACT(model_config_json,'$.submission_id'))=%s", (source['id'],ident))
            existing = cursor.fetchone()
        finally:
            cursor.close()
            conn.close()
        if not existing:
            values = dict(submission['values'], source_result_id=str(source['id']))
            create_remediation(MultiDict(values), frozen_settings)
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        cursor.execute("SELECT id,status FROM remediation_runs WHERE JSON_UNQUOTE(JSON_EXTRACT(model_config_json,'$.submission_id'))=%s ORDER BY id", (ident,))
        runs = cursor.fetchall()
    finally:
        cursor.close()
        conn.close()
    active = any(row['status'] in {'queued','running'} for row in runs)
    failed = any(row['status']=='failed' for row in sources+runs)
    status = 'remediating' if active else ('completed_with_warnings' if failed else 'completed')
    if not runs:
        status = 'failed'
    store.checkpoint(ident, {'status':status,'experiment_id':submission['experiment_id'],'runs':runs}, revision)
    return True


def tick(store, settings):
    for row in store.list('url_submission'):
        state, _ = store.checkpoint(row['id'])
        if state.get('status') in TERMINAL:
            continue
        with store.named_lock('url-submission-'+row['id']):
            try:
                if advance(store,row['id'],settings):
                    return True
            except Exception as error:
                store.checkpoint(row['id'], dict(state,status='failed',error=str(error)))
                raise
    return False
