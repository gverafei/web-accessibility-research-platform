"""SoftwareX (A11yResearch) screens running on the harness engines."""
from datetime import datetime
from zoneinfo import ZoneInfo

import json

from flask import Blueprint, current_app, flash, jsonify, redirect, render_template, request, session, url_for
from flask_babel import gettext as _

from database import get_connection
from harness.routes import protect
import projects
from settings import get_settings
from routes.experiments import AXE_STANDARDS
from classify_site_categories import CATEGORIES as WEBAIM_SITE_CATEGORIES
from category_models import category_model_options, resolve_category_model
from workspace_pipeline import (MAX_ACQUISITION_URLS, MAX_CAPTURE_NAME, acquisition_urls, enqueue,
                                insert_acquisition, submission_values)

platform_bp = Blueprint('platform', __name__)
MAX_OBSERVATION_NAME = 160


@platform_bp.before_request
def _csrf():
    # Forms send csrf_token; page scripts send the X-CSRF-Token header.
    if request.method == 'POST':
        protect()


def tranco_sample(form):
    """Pinned latest Tranco list and a reproducible stratified sample with reserves."""
    from tranco_sampling import (TrancoImportError, fetch_latest_standard_list, form_strata,
                                 parse_tranco, sample_tranco)
    definitions = form_strata(form)
    try:
        counts = {label: int(form.get(f'tranco_count_{label}', '0')) for label, _n, _l, _u in definitions}
    except ValueError as error:
        raise TrancoImportError('Tranco sample size must be a whole number.') from error
    if any(count < 0 for count in counts.values()) or not any(counts.values()):
        raise TrancoImportError('Choose at least one site in one popularity group.')
    reserves = {label: max(10, count) if count else 0 for label, count in counts.items()}
    seed = form.get('tranco_seed', '').strip()
    list_bytes, filename, list_id = fetch_latest_standard_list()
    ranking, frame = parse_tranco(list_bytes, filename)
    candidates, strata = sample_tranco(ranking, list_id, seed, counts, reserves, strata_definitions=definitions)
    urls = [item['url'] for item in candidates if item['role'] == 'selected']
    metadata = {**frame, 'list_id': list_id, 'sampling_seed': seed,
                'sample_per_stratum': max(counts.values()), 'reserve_per_stratum': max(reserves.values()),
                'strata': strata, 'candidates': candidates}
    return urls, metadata


@platform_bp.route('/acquisition/new', methods=['GET', 'POST'])
def new_acquisition():
    """Harness acquisition only: live capture, Axe and Lighthouse; no models."""
    from tranco_sampling import TRANCO_STRATA, TrancoImportError
    form = request.form if request.method == 'POST' else {}
    source_type = form.get('source_type', 'url') if form else 'url'
    if request.method == 'POST':
        if current_app.config.get('READ_ONLY'):
            flash(_('This instance is read-only.'), 'danger')
        elif source_type not in ('url', 'tranco'):
            flash(_('Choose a valid acquisition source.'), 'danger')
        else:
            try:
                title = form.get('title', '').strip()
                if len(title) > MAX_CAPTURE_NAME:
                    raise ValueError('Use an evaluation name of at most 160 characters.')
                tranco = None
                if source_type == 'tranco':
                    urls, tranco = tranco_sample(form)
                else:
                    urls = acquisition_urls(form.get('urls', ''))
                settings = get_settings()
                standard = form.get('axe_standard') or 'wcag22aa'
                if standard not in AXE_STANDARDS:
                    raise ValueError('Choose a supported accessibility standard.')
                from harness.contracts import VIEWPORTS
                viewport = form.get('viewport') or '1920x1080'
                if viewport not in VIEWPORTS:
                    raise ValueError('Choose a supported screen size.')
                from harness.acquisition_verification import verifier_choices
                verification_model = form.get('verification_model') or None
                if verification_model and verification_model not in {c['model'] for c in verifier_choices(settings)}:
                    raise ValueError('Select an enabled vision decision model to verify acquisitions.')
                settings = dict(settings, axe_standard=standard, viewport=viewport,
                                verify_acquisitions=form.get('verify_acquisitions') == 'on',
                                keep_blocked_pages=form.get('keep_blocked_pages') == 'on',
                                verification_model=verification_model)
                created = datetime.now(ZoneInfo(settings['app_timezone'])).replace(tzinfo=None)
                title = title or created.strftime('%Y-%m-%d %H:%M')
                auto_remediate = form.get('auto_remediate') == 'on'
                if auto_remediate:
                    # Same chain as the browser extension: acquire and evaluate, then one
                    # remediation run per acquired page (processed one at a time).
                    experiment_id = _queue_with_remediation(form, settings, urls, title, source_type)
                conn = get_connection()
                cursor = conn.cursor()
                try:
                    if not auto_remediate:
                        experiment_id = insert_acquisition(
                            cursor, title, urls, settings,
                            form.get('reuse_cached_results') == 'on', session.get('language', 'en'), created,
                            source_type)
                    if tranco:
                        cursor.execute("""INSERT INTO tranco_samples (
                                experiment_id, list_id, list_sha256, source_filename, frame_size, sampling_seed,
                                sample_per_stratum, reserve_per_stratum, strata, candidates, created_at
                            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                            (experiment_id, tranco['list_id'], tranco['list_sha256'], tranco['source_filename'],
                             tranco['frame_size'], tranco['sampling_seed'], tranco['sample_per_stratum'],
                             tranco['reserve_per_stratum'], json.dumps(tranco['strata']),
                             json.dumps(tranco['candidates']), created))
                    conn.commit()
                except Exception:
                    conn.rollback()
                    raise
                finally:
                    cursor.close()
                    conn.close()
            except (ValueError, TrancoImportError) as error:
                flash(_(str(error)), 'danger')
            else:
                flash(_('Acquisition queued: %(count)s URL(s).', count=len(urls)), 'success')
                if auto_remediate:
                    flash(_('Each acquired page will be remediated automatically when the evaluation finishes.'), 'info')
                return redirect(url_for('experiments.experiment_report', experiment_id=experiment_id))
    from harness.acquisition_verification import verifier_choices
    try:
        verifiers = verifier_choices(get_settings())
    except Exception:
        verifiers = []
    remediation = _remediation_options()
    return render_template('acquisition_new.html', form_values=form, source_type=source_type,
                           verifiers=verifiers, max_urls=MAX_ACQUISITION_URLS, **remediation,
                           tranco_strata=TRANCO_STRATA,
                           default_axe_standard='wcag22aa')


def _remediation_options():
    """Models, policies and per-page limits offered for automatic remediation."""
    from intervention_policies import DEFAULT_POLICY, translated_policies
    from remediation_model_choices import model_choices
    from remediation_recipes import common_conditions
    from routes.extension_api import DEFAULT_LIMITS, _available
    try:
        settings = get_settings()
        models = model_choices(settings)
        available = _available(settings)
        controls = common_conditions(settings)
    except Exception:
        models, available, controls = [], {'corpora': [], 'verifiers': []}, {'axe': 5, 'lighthouse': 90}
    default = next((m['id'] for m in models if m.get('is_default')), models[0]['id'] if models else None)
    try:
        ibm_default = int(get_settings().get('remediation_min_ibm_score') or 85)
    except Exception:
        ibm_default = 10
    return {'remediation_models': models, 'default_model': default,
            'remediation_policies': translated_policies(_), 'default_policy': DEFAULT_POLICY,
            'remediation_ready': bool(models and available['corpora'] and available['verifiers']),
            'remediation_limits': {'cost_usd': DEFAULT_LIMITS['max_cost_usd'],
                                   'iterations': DEFAULT_LIMITS['max_iterations'],
                                   'minutes': int(DEFAULT_LIMITS['max_execution_seconds']) // 60,
                                   'axe': controls['axe'], 'lighthouse': controls['lighthouse'],
                                   'ibm': ibm_default}}


def _queue_with_remediation(form, settings, urls, title, source_type):
    """Queue the acquisition through the workspace pipeline, which remediates each completed page."""
    from remediation_recipes import common_conditions
    from routes.extension_api import DEFAULT_LIMITS, _available, _store
    available = _available(settings)
    if not available['corpora'] or not available['verifiers']:
        raise ValueError('Automatic remediation needs an ACT corpus and a capture verification model.')
    controls = common_conditions(settings)
    verifier = next((item['id'] for item in available['verifiers'] if item.get('is_default')),
                    available['verifiers'][0]['id'])
    values = {**DEFAULT_LIMITS, 'urls': '\n'.join(urls), 'strategy': form.get('strategy') or 'P2',
              'selected_model': form.get('selected_model', ''), 'capture_name': title,
              'max_axe': str(controls['axe']), 'min_lighthouse': str(controls['lighthouse']),
              'harness_corpus': available['corpora'][0]['id'], 'harness_verifier': verifier,
              'axe_standard': settings['axe_standard'], 'viewport': settings['viewport'], 'verified_cache': 'on'}
    if form.get('act_grounding') == 'on':
        values['act_grounding'] = 'on'
    values['min_ibm_score'] = form.get('min_ibm_score') or settings.get('remediation_min_ibm_score', '85')
    if form.get('reuse_cached_results') == 'on':
        values['reuse_cached_results'] = 'on'
    # Tranco samples may exceed the typed-URL limit; they were validated by the sampler.
    submission = submission_values(values if source_type == 'url' else dict(values, urls=urls[0]), settings, available)
    submission['urls'] = urls
    submission['source_type'] = source_type
    store = _store()
    ident = enqueue(store, submission, settings, session.get('language', 'en'))
    return store.get(ident)['data']['experiment_id']


def _own_category_job(job):
    return job if job and (job.get('project_id') or projects.GENERAL) == projects.current() else None


@platform_bp.get('/urls')
def manage_urls():
    """Unique acquired URLs (latest completed result) with name and WebAIM category."""
    conn = get_connection(); cursor = conn.cursor(dictionary=True)
    try:
        cursor.execute("SELECT * FROM url_category_jobs WHERE id=1")
        category_job = _own_category_job(cursor.fetchone())
    finally:
        cursor.close(); conn.close()
    return render_template('manage_urls.html', site_categories=WEBAIM_SITE_CATEGORIES,
                           category_job=category_job, uncategorized_count=0)


@platform_bp.get('/urls/data')
def managed_urls_data():
    from managed_url_catalog import fetch_catalog_page
    conn = get_connection(); cursor = conn.cursor(dictionary=True)
    try:
        data = fetch_catalog_page(cursor, request.args)
        rows = data.pop('pages')
        data['html'] = render_template('_managed_url_rows.html', pages=rows,
                                       site_categories=WEBAIM_SITE_CATEGORIES, offset=data['offset'])
        return jsonify({'ok': True, **data})
    finally:
        cursor.close(); conn.close()


@platform_bp.get('/urls/category-models')
def managed_url_category_models():
    choices, local_error = category_model_options(get_settings())
    return jsonify(models=[{key: item[key] for key in
        ('id', 'model', 'label', 'provider', 'enabled', 'is_default')} for item in choices],
        local_error=local_error)


@platform_bp.post('/results/<int:result_id>/display-name')
def rename_result(result_id):
    payload = request.get_json(silent=True) or request.form
    display_name = (payload.get('display_name') or '').strip()
    if not display_name or len(display_name) > MAX_OBSERVATION_NAME:
        return jsonify({'ok': False, 'error': _('Use a name between 1 and %(count)s characters.', count=MAX_OBSERVATION_NAME)}), 400
    conn = get_connection(); cursor = conn.cursor(dictionary=True)
    try:
        cursor.execute('SELECT id,normalized_url FROM experiment_results WHERE id=%s', (result_id,))
        result = cursor.fetchone()
        if not result:
            return jsonify({'ok': False, 'error': _('The observation does not exist.')}), 404
        if result.get('normalized_url'):
            cursor.execute('UPDATE experiment_results SET display_name=%s WHERE normalized_url=%s AND experiment_id IN (SELECT id FROM experiments WHERE project_id=%s)',
                           (display_name, result['normalized_url'], projects.current()))
            cursor.execute("""UPDATE comparison_members m JOIN experiment_results r ON r.id=m.source_result_id
                              SET m.display_name=%s WHERE r.normalized_url=%s AND r.experiment_id IN (SELECT id FROM experiments WHERE project_id=%s)""",
                           (display_name, result['normalized_url'], projects.current()))
        else:
            cursor.execute('UPDATE experiment_results SET display_name=%s WHERE id=%s', (display_name, result_id))
            cursor.execute('UPDATE comparison_members SET display_name=%s WHERE source_result_id=%s', (display_name, result_id))
        conn.commit()
    finally:
        cursor.close(); conn.close()
    return jsonify({'ok': True, 'display_name': display_name})


@platform_bp.post('/urls/<int:result_id>/site-category')
def update_url_site_category(result_id):
    payload = request.get_json(silent=True) or request.form
    category = str(payload.get('site_category') or '').strip()
    if category not in WEBAIM_SITE_CATEGORIES:
        return jsonify({'ok': False, 'error': _('Select a category from the WebAIM vocabulary.')}), 400
    conn = get_connection(); cursor = conn.cursor(dictionary=True)
    try:
        cursor.execute('SELECT id,normalized_url FROM experiment_results WHERE id=%s', (result_id,))
        result = cursor.fetchone()
        if not result:
            return jsonify({'ok': False, 'error': _('The observation does not exist.')}), 404
        source = 'manual · closed WebAIM 2026 vocabulary'
        if result.get('normalized_url'):
            cursor.execute('UPDATE experiment_results SET site_category=%s,site_category_source=%s WHERE normalized_url=%s AND experiment_id IN (SELECT id FROM experiments WHERE project_id=%s)',
                           (category, source, result['normalized_url'], projects.current()))
        else:
            cursor.execute('UPDATE experiment_results SET site_category=%s,site_category_source=%s WHERE id=%s',
                           (category, source, result_id))
        conn.commit()
    finally:
        cursor.close(); conn.close()
    return jsonify({'ok': True, 'site_category': category, 'source': source})


@platform_bp.post('/urls/auto-categorize')
def auto_categorize_managed_urls():
    """Queue a categorization job; the worker runs it with the chosen model."""
    payload = request.get_json(silent=True) or {}
    settings = get_settings()
    try:
        model_config = resolve_category_model(str(payload.get('model') or 'local'), settings)
    except (ValueError, TypeError):
        return jsonify({'ok': False, 'error': _('Select an available category model.')}), 400
    raw_scope = payload.get('experiment_id')
    try:
        scope_id = int(raw_scope) if raw_scope is not None else None
        if scope_id is not None and scope_id < 1:
            raise ValueError('Invalid scope')
    except (TypeError, ValueError):
        return jsonify({'ok': False, 'error': _('Invalid evaluation.')}), 400
    conn = get_connection(); cursor = conn.cursor(dictionary=True)
    try:
        cursor.execute('SELECT * FROM url_category_jobs WHERE id=1 FOR UPDATE')
        existing = cursor.fetchone()
        if existing and existing.get('status') in {'queued', 'running', 'stopping'}:
            if not _own_category_job(existing):
                return jsonify({'ok': False, 'error': _('Pages of another project are being categorized. Try again when that finishes.')}), 409
            return jsonify({'ok': True, 'job': existing})
        if scope_id:
            cursor.execute('SELECT status FROM experiments WHERE id=%s', (scope_id,))
            scoped = cursor.fetchone()
            if not scoped or scoped['status'] != 'completed':
                return jsonify({'ok': False, 'error': _('Wait until the evaluation is completed.')}), 400
        scope_sql = ' AND r.experiment_id=%s' if scope_id else ' AND r.experiment_id IN (SELECT id FROM experiments WHERE project_id=%s)'
        cursor.execute("""SELECT COUNT(*) total FROM (
                 SELECT r.site_category,ROW_NUMBER() OVER (
                   PARTITION BY COALESCE(r.normalized_url,CONCAT('id:',r.id))
                   ORDER BY COALESCE(r.evaluated_at,r.created_at) DESC,r.id DESC
                 ) result_rank
                 FROM experiment_results r WHERE r.status='completed'""" + scope_sql + """
               ) ranked WHERE result_rank=1 AND site_category IS NULL""",
            (scope_id or projects.current(),))
        total = int((cursor.fetchone() or {}).get('total') or 0)
        if not total:
            return jsonify({'ok': True, 'job': {'status': 'completed', 'total_urls': 0, 'completed_urls': 0}})
        cursor.execute("""INSERT INTO url_category_jobs
               (id,status,total_urls,completed_urls,model,model_config_json,experiment_id,project_id,error_message,created_at,updated_at)
               VALUES (1,'queued',%s,0,%s,%s,%s,%s,NULL,NOW(),NOW())
               ON DUPLICATE KEY UPDATE status='queued',total_urls=VALUES(total_urls),
                 completed_urls=0,model=VALUES(model),model_config_json=VALUES(model_config_json),input_tokens=0,output_tokens=0,cost_usd=0,
                 experiment_id=VALUES(experiment_id),project_id=VALUES(project_id),error_message=NULL,created_at=NOW(),updated_at=NOW()""",
            (total, model_config['model'], json.dumps(model_config), scope_id, projects.current()))
        conn.commit()
    finally:
        cursor.close(); conn.close()
    return jsonify({'ok': True, 'job': {'status': 'queued', 'total_urls': total, 'completed_urls': 0,
                                        'model': model_config['model'], 'experiment_id': scope_id}})


@platform_bp.get('/urls/auto-categorize/status')
def managed_url_categorization_status():
    conn = get_connection(); cursor = conn.cursor(dictionary=True)
    try:
        cursor.execute('SELECT * FROM url_category_jobs WHERE id=1')
        job = _own_category_job(cursor.fetchone()) or {'status': 'idle', 'total_urls': 0, 'completed_urls': 0}
    finally:
        cursor.close(); conn.close()
    return jsonify({'ok': True, 'job': job})


@platform_bp.post('/urls/auto-categorize/stop')
def stop_managed_url_categorization():
    conn = get_connection(); cursor = conn.cursor()
    try:
        cursor.execute("""UPDATE url_category_jobs SET status='stopping',updated_at=NOW()
                          WHERE id=1 AND status IN ('queued','running')""")
        conn.commit()
    finally:
        cursor.close(); conn.close()
    return jsonify({'ok': True})


# Combine, remove pages and import share this blueprint.
from routes import platform_comparisons, platform_evaluations  # noqa: E402,F401
