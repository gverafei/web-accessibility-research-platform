"""Browser extension API on the harness engines.

The side panel submits the current page with a repair model and a P0–P5
policy. The request goes through the same path as New remediation: a
verified live acquisition (or a stored capture whose frozen evidence is
complete), then a harness remediation run. Nothing here calls a model; the
worker does, under the per-URL limits of the New remediation page.

Only browser-extension origins may call it: other origins get no CORS grant,
and every POST must be JSON, so a web page cannot submit work on its own.
"""
import hashlib
import json
from contextlib import nullcontext
from pathlib import Path

from flask import Blueprint, Response, current_app, jsonify, request, send_file, url_for
from flask_babel import force_locale, gettext

import projects
from dataset_storage import DATASET_ROOT
from database import get_connection
from harness.decision_models import decision_choices
from harness.store import Store
from intervention_policies import DEFAULT_POLICY, POLICY_KEYS, TIER_COLORS, translated_policies
from remediation_model_choices import model_choices
from remediation_recipes import common_conditions
from remediation_report_presentation import progress_presentation
from result_portability import normalize_url
from routes.workspace import configuration_options
from settings import get_settings
from workspace_pipeline import acquisition_urls, enqueue, submission_values

extension_api_bp = Blueprint('extension_api', __name__, url_prefix='/api/browser-extension')

EXTENSION_ORIGINS = ('chrome-extension://', 'moz-extension://')
TERMINAL = {'accepted', 'completed_with_warnings', 'failed', 'stopped'}
DELIVERABLE = {'accepted', 'completed_with_warnings'}
# Same per-URL limits the New remediation page proposes.
DEFAULT_LIMITS = {'max_cost_usd': '2', 'max_iterations': '10', 'max_execution_seconds': '900'}


def _in_panel_language():
    """The panel sends its language as Accept-Language; records keep the original English text."""
    language = request.accept_languages.best_match(['en', 'es'])
    return force_locale(language) if language else nullcontext()


def _error(message, status):
    with _in_panel_language():
        return jsonify({'error': gettext(message)}), status


def _origin_allowed(origin):
    return not origin or origin.startswith(EXTENSION_ORIGINS) or origin == request.host_url.rstrip('/')


@extension_api_bp.before_request
def only_the_extension():
    if not _origin_allowed(request.headers.get('Origin', '')):
        return jsonify({'error': 'This API only accepts requests from the browser extension.'}), 403
    if request.method == 'POST' and not request.is_json:
        return jsonify({'error': 'Send a JSON body.'}), 415
    return None


@extension_api_bp.after_request
def allow_the_extension(response):
    origin = request.headers.get('Origin', '')
    if origin.startswith(EXTENSION_ORIGINS):
        response.headers['Access-Control-Allow-Origin'] = origin
        response.headers['Access-Control-Allow-Headers'] = 'Content-Type'
        response.headers['Access-Control-Allow-Methods'] = 'GET, POST, OPTIONS'
        response.headers['Vary'] = 'Origin'
    response.headers['Cache-Control'] = 'no-store'
    return response


@extension_api_bp.route('/<path:_path>', methods=['OPTIONS'])
def preflight(_path):
    return ('', 204)


def _store():
    return Store(current_app.config.get('HARNESS_ROOT'))


def _available(settings):
    return configuration_options(settings, _store())


@extension_api_bp.get('/configuration')
def configuration():
    settings = get_settings()
    models = model_choices(settings)
    available = _available(settings)
    destinations = projects.choices()
    ui_copy = {}
    for locale in ('en', 'es'):
        with force_locale(locale):
            ui_copy[locale] = {
                'policies': [{'key': key, 'name': name, 'input': source, 'detail': detail}
                             for key, name, source, detail, _color in translated_policies(gettext)],
                'tiers': {'local': gettext('Local'), 'low': gettext('Light'), 'medium': gettext('Medium'),
                          'high': gettext('High'), 'xhigh': gettext('Extra high'), 'max': gettext('Ultra')},
                'adaptive': gettext('For each page the decision model picks one of the enabled models and can change it as it measures.'),
                'decision': gettext('Decision model:'),
            }
    missing = []
    if not available['corpora']:
        missing.append('ACT corpus')
    if not available['verifiers']:
        missing.append('capture verification model')
    default = next((model['id'] for model in models if model.get('is_default')), models[0]['id'] if models else None)
    return jsonify({
        'engine': 'harness',
        'models': [{'id': m['id'], 'name': m['name'], 'model': m.get('model'), 'tier': m.get('tier'),
                    'reasoning_effort': m.get('reasoning_effort'),
                    'color': m.get('color') or TIER_COLORS.get(m.get('tier'), '#2686c9')} for m in models],
        'default_model': default,
        'policies': [{'key': key, 'color': color} for key, _n, _s, _d, color in translated_policies(str)],
        'default_policy': DEFAULT_POLICY,
        # Under P5 the model is not chosen: as on New remediation, the default one is the reference.
        'decision_model': next((choice['name'] for choice in decision_choices(settings) if choice.get('is_default')), None),
        'projects': destinations,
        'default_project': projects.default_choice(destinations),
        'limits': {'cost_usd': float(DEFAULT_LIMITS['max_cost_usd']),
                   'iterations': int(DEFAULT_LIMITS['max_iterations']),
                   'seconds': int(DEFAULT_LIMITS['max_execution_seconds'])},
        'ready': not missing and bool(models),
        'missing': missing,
        'ui_copy': ui_copy,
    })


def _identity(config):
    """What makes two submissions the same experiment for one URL."""
    return (config.get('selected_model'), config.get('strategy'), bool(config.get('act_grounding')))


def _candidate(path):
    resolved = Path(path).resolve() if path else None
    root = (Path(DATASET_ROOT) / 'remediations').resolve()
    return resolved if resolved and root in resolved.parents and resolved.is_file() else None


def _reusable(cursor, normalized, config, project_id):
    """An identical earlier request of the project still running, or finished with a deliverable candidate."""
    cursor.execute("""SELECT b.*, r.status run_status, i.output_path, e.status acquisition_status
        FROM browser_remediation_requests b
        LEFT JOIN remediation_runs r ON r.id=b.remediation_run_id
        LEFT JOIN remediation_iterations i ON i.id=r.accepted_iteration_id AND i.run_id=r.id
        JOIN experiments e ON e.id=b.acquisition_experiment_id
        WHERE b.normalized_url=%s AND e.project_id=%s ORDER BY b.id DESC LIMIT 50""", (normalized, project_id))
    for item in cursor.fetchall():
        try:
            saved = json.loads(item.get('configuration_json') or 'null') or {}
        except (TypeError, ValueError):
            continue
        if saved.get('engine') != 'harness' or _identity(saved) != _identity(config):
            continue
        if not item.get('remediation_run_id'):
            if item.get('acquisition_status') in {'queued', 'running'} or (
                    item.get('acquisition_status') == 'completed' and item.get('status') != 'failed'):
                return item
            continue
        if item.get('run_status') in {'queued', 'running'}:
            return item
        if item.get('run_status') in DELIVERABLE and _candidate(item.get('output_path')):
            return item
    return None


def _stored_run(cursor, normalized, config, project_id):
    """A remediation of the page launched from the platform in this project, with the same policy,
    RAG-ACT and (except under P5, whose model is not chosen) the same model, still deliverable."""
    marks = ','.join(['%s'] * len(DELIVERABLE))
    cursor.execute(f"""SELECT rr.id run_id, rr.status run_status, r.experiment_id, i.output_path
        FROM remediation_runs rr JOIN experiment_results r ON r.id=rr.source_result_id
        JOIN experiments e ON e.id=r.experiment_id
        JOIN remediation_iterations i ON i.id=rr.accepted_iteration_id AND i.run_id=rr.id
        WHERE r.normalized_url=%s AND e.project_id=%s AND rr.status IN ({marks})
          AND JSON_UNQUOTE(JSON_EXTRACT(rr.model_config_json,'$.policy'))=%s AND rr.use_rag=%s
          AND (%s='P5' OR JSON_UNQUOTE(JSON_EXTRACT(rr.model_config_json,'$.id'))=%s)
        ORDER BY rr.completed_at DESC, rr.id DESC LIMIT 20""",
        (normalized, project_id, *sorted(DELIVERABLE), config['strategy'], bool(config['act_grounding']),
         config['strategy'], config['selected_model']))
    return next((row for row in cursor.fetchall() if _candidate(row.get('output_path'))), None)


@extension_api_bp.post('/requests')
def create_request():
    payload = request.get_json(silent=True) or {}
    raw_url = str(payload.get('url') or '').strip()
    try:
        url = acquisition_urls(raw_url)[0]
    except (ValueError, IndexError):
        return _error('Open a public HTTP or HTTPS page first.', 400)
    force_rerun = payload.get('force_rerun', False)
    use_act = payload.get('use_rag', True)
    if not isinstance(force_rerun, bool) or not isinstance(use_act, bool):
        return _error('force_rerun and use_rag must be JSON booleans.', 400)
    strategy = str(payload.get('strategy') or DEFAULT_POLICY)
    if strategy not in POLICY_KEYS:
        return _error('Choose a policy from P0 to P5.', 400)
    destinations = projects.choices()
    project_id = payload.get('project_id')
    if project_id is None:
        project_id = projects.default_choice(destinations)
        if project_id is None:
            return _error('Choose the project where the remediation will be stored.', 400)
    elif project_id not in {project['id'] for project in destinations}:
        return _error('The chosen project was deleted. Choose another one.', 409)
    settings = get_settings()
    available = _available(settings)
    if not available['corpora'] or not available['verifiers']:
        return _error('The platform has no ACT corpus or capture verification model yet. Configure them in the web platform first.', 409)
    controls = common_conditions(settings)
    verifier = next((item['id'] for item in available['verifiers'] if item.get('is_default')),
                    available['verifiers'][0]['id'])
    form = {**DEFAULT_LIMITS, 'urls': url, 'strategy': strategy,
            'selected_model': str(payload.get('selected_model') or ''),
            'max_axe': str(controls['axe']), 'min_lighthouse': str(controls['lighthouse']),
            'harness_corpus': available['corpora'][0]['id'], 'harness_verifier': verifier,
            'capture_name': f'Browser extension · {url}'[:160]}
    if use_act:
        form['act_grounding'] = 'on'
    if not force_rerun:
        form['verified_cache'] = form['reuse_cached_results'] = 'on'
    try:
        submission = submission_values(form, settings, available)
    except ValueError as error:
        return _error(str(error), 400)
    normalized = normalize_url(url)
    config = {'engine': 'harness', 'selected_model': submission['values']['selected_model'],
              'strategy': strategy, 'act_grounding': use_act}
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        # Serialize submissions for one URL, including simultaneous panel clicks.
        cursor.execute('SELECT GET_LOCK(%s,10) locked',
                       ('extension:' + hashlib.sha256(normalized.encode()).hexdigest()[:48],))
        if not (cursor.fetchone() or {}).get('locked'):
            return _error('Another request is being submitted. Please retry.', 409)
        if not force_rerun:
            existing = _reusable(cursor, normalized, config, project_id)
            if existing:
                return jsonify({'id': existing['id'], 'status': existing.get('run_status') or 'acquiring',
                                'reused': True}), 200
            stored = _stored_run(cursor, normalized, config, project_id)
            if stored:
                # Followed like any request of the panel; nothing is acquired or remediated again.
                cursor.execute("""INSERT INTO browser_remediation_requests
                    (url,normalized_url,acquisition_experiment_id,remediation_run_id,model_cost_tier,preservation_level,
                     use_rag,status,created_at,updated_at,configuration_json)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,NOW(),NOW(),%s)""",
                    (url, normalized, stored['experiment_id'], stored['run_id'], _tier(settings, config['selected_model']),
                     int(strategy[1]), use_act, stored['run_status'], json.dumps(dict(config, reused_run_id=stored['run_id']))))
                conn.commit()
                return jsonify({'id': cursor.lastrowid, 'status': stored['run_status'], 'reused': True}), 200
        store = _store()
        projects.use(project_id)
        ident = enqueue(store, submission, settings, 'es')
        experiment_id = store.get(ident)['data']['experiment_id']
        config['submission_id'] = ident
        cursor.execute("""INSERT INTO browser_remediation_requests
            (url,normalized_url,acquisition_experiment_id,model_cost_tier,preservation_level,
             use_rag,status,created_at,updated_at,configuration_json)
            VALUES (%s,%s,%s,%s,%s,%s,'acquiring',NOW(),NOW(),%s)""",
            (url, normalized, experiment_id, _tier(settings, config['selected_model']), int(strategy[1]),
             use_act, json.dumps(config)))
        request_id = cursor.lastrowid
        conn.commit()
        return jsonify({'id': request_id, 'status': 'acquiring', 'reused': False}), 202
    finally:
        cursor.close()
        conn.close()  # Also releases the URL lock.


def _tier(settings, model_id):
    return next((m.get('tier') or 'low' for m in model_choices(settings) if m['id'] == model_id), 'low')


def request_payload(cursor, item):
    config = json.loads(item.get('configuration_json') or '{}')
    if config.get('engine') != 'harness':
        return {'status': 'failed', 'message': 'This request was made by an older platform. Submit it again.'}
    if not item.get('remediation_run_id'):
        cursor.execute("""SELECT rr.id FROM remediation_runs rr
            WHERE JSON_UNQUOTE(JSON_EXTRACT(rr.model_config_json,'$.submission_id'))=%s ORDER BY rr.id LIMIT 1""",
            (config.get('submission_id'),))
        run = cursor.fetchone()
        if run:
            item['remediation_run_id'] = run['id']
            cursor.execute("UPDATE browser_remediation_requests SET remediation_run_id=%s WHERE id=%s",
                           (run['id'], item['id']))
        else:
            cursor.execute('SELECT status FROM experiments WHERE id=%s', (item.get('acquisition_experiment_id'),))
            experiment = cursor.fetchone()
            if not experiment:
                return {'status': 'failed', 'message': 'The acquisition record was removed.'}
            if experiment['status'] in {'completed', 'failed'}:
                cursor.execute("""SELECT status,error_message FROM experiment_results WHERE experiment_id=%s
                    ORDER BY id DESC LIMIT 1""", (item['acquisition_experiment_id'],))
                result = cursor.fetchone() or {}
                if result.get('status') != 'completed':
                    return {'status': 'failed',
                            'message': result.get('error_message') or 'The page could not be acquired.'}
                return {'status': 'preparing', 'phase': 'Transform', 'progress': 20,
                        'message': 'Page acquired. Verifying the frozen capture before remediation.'}
            return {'status': 'acquiring', 'phase': 'Acquire', 'progress': 10,
                    'message': 'Capturing and measuring the original page.'}
    cursor.execute("""SELECT rr.*, r.axe_wcag_violations original_axe_value, r.lighthouse_score original_lighthouse_value, r.ibm_violations original_ibm_value, r.ibm_score original_ibm_score_value, p.name project_name
        FROM remediation_runs rr JOIN experiment_results r ON r.id=rr.source_result_id
        JOIN experiments e ON e.id=r.experiment_id LEFT JOIN projects p ON p.id=e.project_id WHERE rr.id=%s""",
        (item['remediation_run_id'],))
    run = cursor.fetchone()
    if not run:
        return {'status': 'failed', 'message': 'The remediation run was removed.'}
    result = {'status': run['status'], 'phase': run.get('current_phase'),
              'progress': run.get('progress_percent') or 0,
              'message': run.get('progress_message') or 'Waiting for the remediation worker.',
              'run_id': run['id'],
              'configuration': {'selectedModel': config.get('selected_model'), 'strategy': config.get('strategy'),
                                'rag': bool(config.get('act_grounding')),
                                'projectName': run.get('project_name')}}
    # Only the candidate the harness retained is delivered; when it kept the
    # original, there is nothing to apply.
    iteration = run.get('accepted_iteration_id')
    if iteration and run['status'] in DELIVERABLE:
        result['candidate_url'] = url_for('extension_api.request_candidate', request_id=item['id'], _external=True)
        result['candidate_accepted'] = run['status'] == 'accepted'
        result['candidate_available'] = True
    if run['status'] in TERMINAL:
        final = {}  # Empty when the original was retained.
        if iteration:
            cursor.execute('SELECT axe_wcag_violations,axe_violations,lighthouse_score,ibm_violations,ibm_score FROM remediation_iterations WHERE id=%s',
                           (iteration,))
            row = cursor.fetchone() or {}
            final = {'axe': row.get('axe_wcag_violations') if row.get('axe_wcag_violations') is not None
                     else row.get('axe_violations'), 'lighthouse': row.get('lighthouse_score'), 'ibm': row.get('ibm_violations'), 'ibm_score': row.get('ibm_score')}
        result['measurements'] = {
            'original': {'axe': run.get('baseline_axe') if run.get('baseline_axe') is not None else run.get('original_axe_value'),
                         'lighthouse': run.get('baseline_lighthouse') if run.get('baseline_lighthouse') is not None
                         else run.get('original_lighthouse_value'),
                         'ibm': run.get('baseline_ibm') if run.get('baseline_ibm') is not None else run.get('original_ibm_value'),
                         'ibm_score': run.get('baseline_ibm_score') if run.get('baseline_ibm_score') is not None else run.get('original_ibm_score_value')},
            'final': final,
            # Without targets the run improves within its limits; its stored 0/100 are not goals.
            'targets': {} if run.get('targets_enabled') == 0 else {
                        'axe': run.get('max_axe'), 'lighthouse': run.get('min_lighthouse'), 'ibm': run.get('max_ibm'), 'ibm_score': run.get('min_ibm_score')},
        }
        result['report_url'] = url_for('remediation.run_detail', run_id=run['id'], _external=True)
    return result


def _respond(cursor, conn, item):
    result = request_payload(cursor, item)
    cursor.execute("UPDATE browser_remediation_requests SET status=%s,error_message=%s,updated_at=NOW() WHERE id=%s",
                   (result['status'], result.get('message') if result['status'] == 'failed' else None, item['id']))
    conn.commit()
    with _in_panel_language():
        result['message'] = progress_presentation(result.get('message'), gettext)
    return jsonify({'id': item['id'], 'url': item['url'], **result})


@extension_api_bp.get('/requests/<int:request_id>')
def get_request(request_id):
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        cursor.execute('SELECT * FROM browser_remediation_requests WHERE id=%s FOR UPDATE', (request_id,))
        item = cursor.fetchone()
        if not item:
            return _error('Request not found.', 404)
        return _respond(cursor, conn, item)
    finally:
        cursor.close()
        conn.close()


@extension_api_bp.get('/requests/latest')
def latest_request():
    try:
        url = acquisition_urls(str(request.args.get('url') or ''))[0]
    except (ValueError, IndexError):
        return _error('A valid HTTP or HTTPS URL is required.', 400)
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        project_id = request.args.get('project_id', type=int)
        cursor.execute("""SELECT b.* FROM browser_remediation_requests b
            JOIN experiments e ON e.id=b.acquisition_experiment_id
            WHERE b.normalized_url=%s AND (%s IS NULL OR e.project_id=%s)
            ORDER BY b.id DESC LIMIT 1""", (normalize_url(url), project_id, project_id))
        item = cursor.fetchone()
        if not item:
            return _error('Request not found.', 404)
        return _respond(cursor, conn, item)
    finally:
        cursor.close()
        conn.close()


@extension_api_bp.get('/requests/<int:request_id>/candidate')
def request_candidate(request_id):
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        cursor.execute("""SELECT rr.id, rr.status, rr.accepted_iteration_id FROM browser_remediation_requests b
            JOIN remediation_runs rr ON rr.id=b.remediation_run_id WHERE b.id=%s""", (request_id,))
        run = cursor.fetchone()
        if not run or run['status'] not in DELIVERABLE:
            return Response(status=404)
        iteration = run.get('accepted_iteration_id')
        cursor.execute('SELECT output_path FROM remediation_iterations WHERE id=%s AND run_id=%s', (iteration, run['id']))
        row = cursor.fetchone()
    finally:
        cursor.close()
        conn.close()
    path = _candidate(row.get('output_path') if row else None)
    return send_file(path, mimetype='text/html', conditional=True) if path else Response(status=404)
