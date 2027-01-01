"""Combine and import evaluations (SoftwareX screens) on harness evidence.

Combined and imported pages keep their frozen evidence (resource package,
viewport segments and observed taxonomy), so a remediation started from them
replays the same capture as one started from the original acquisition.
"""
import json
import os
import zipfile
from datetime import datetime
from zoneinfo import ZoneInfo

from flask import current_app, flash, jsonify, redirect, render_template, request, session, url_for
from flask_babel import gettext as _

from axe_metrics import project_wcag
from database import get_connection
from result_portability import (ARTIFACT_COLUMNS, clone_result, decode_artifacts, decode_evidence,
                                normalize_url, validate_archive_artifacts, validate_portable_payload)
import projects
from routes.platform import platform_bp
from settings import get_settings

MAX_EVALUATION_NAME = 160
EVIDENCE_SUFFIXES = ('.resources.json', '.segments.json')


def now_local():
    return datetime.now(ZoneInfo(get_settings()['app_timezone'])).replace(tzinfo=None)


def _close(cursor, conn):
    cursor.close()
    conn.close()


@platform_bp.route('/experiments/compose', methods=['GET', 'POST'])
def compose():
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    if request.method == 'GET':
        try:
            cursor.execute("""SELECT r.*, e.title AS source_title, e.source_type AS experiment_source_type
                FROM experiment_results r JOIN experiments e ON e.id = r.experiment_id
                WHERE r.status = 'completed' AND e.status = 'completed' AND e.project_id = %s
                ORDER BY e.id DESC, COALESCE(r.evaluated_at, r.created_at) DESC, r.id DESC""", (projects.current(),))
            available_results = [project_wcag(row) for row in cursor.fetchall()]
            cursor.execute("SELECT id, title, source_type FROM experiments WHERE status = 'completed' AND project_id = %s ORDER BY created_at DESC",
                           (projects.current(),))
            targets = cursor.fetchall()
            selected_target_id = request.args.get('target', type=int)
            selected_target = next((item for item in targets if item['id'] == selected_target_id), None)
            selected_target_id = selected_target['id'] if selected_target else None
            target_results = []
            if selected_target_id:
                cursor.execute("""SELECT id, url, normalized_url, status, error_message, provenance, evaluated_at,
                       created_at, axe_wcag_violations AS axe_violations, ibm_violations, lighthouse_score, display_name
                    FROM experiment_results WHERE experiment_id=%s ORDER BY id""", (selected_target_id,))
                target_results = cursor.fetchall()
        finally:
            _close(cursor, conn)
        return render_template('compose.html', available_results=available_results, targets=targets,
                               selected_target_id=selected_target_id, selected_target=selected_target,
                               target_results=target_results)

    ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest'

    def refuse(message, status, category='warning'):
        _close(cursor, conn)
        if ajax:
            return jsonify({'ok': False, 'message': message}), status
        flash(message, category)
        return redirect(url_for('platform.compose'))

    selected_ids = []
    for value in request.form.getlist('result_ids'):
        try:
            selected_ids.append(int(value))
        except ValueError:
            continue
    if not selected_ids:
        return refuse(_('Select at least one stored URL result.'), 400)
    placeholders = ','.join(['%s'] * len(selected_ids))
    cursor.execute(f"""SELECT r.* FROM experiment_results r JOIN experiments e ON e.id = r.experiment_id
        WHERE r.id IN ({placeholders}) AND r.status = 'completed' AND e.project_id = %s ORDER BY r.id""",
        [*selected_ids, projects.current()])
    by_id = {row['id']: row for row in cursor.fetchall()}
    sources = [by_id[result_id] for result_id in selected_ids if result_id in by_id]
    if not sources:
        return refuse(_('The selected stored results no longer exist.'), 404)

    target_value = request.form.get('target_experiment', 'new')
    added_rows = []
    try:
        if target_value == 'new':
            title = request.form.get('title', '').strip() or _(
                'Combined evaluation %(timestamp)s', timestamp=now_local().strftime('%Y-%m-%d %H:%M:%S'))
            if len(title) > MAX_EVALUATION_NAME:
                return refuse(_('Use a name between 1 and %(count)s characters.', count=MAX_EVALUATION_NAME), 400)
            urls = list(dict.fromkeys(item['url'] for item in sources))
            cursor.execute("""INSERT INTO experiments (
                    title, urls, include_semantic, axe_standard, axe_include_best_practices,
                    reuse_cached_results, experiment_origin, source_type, resource_policy, language, status,
                    created_at, completed_at, project_id
                ) VALUES (%s,%s,FALSE,'mixed',FALSE,FALSE,'composed','url','external',%s,'completed',%s,%s,%s)""",
                (title, '\n'.join(urls), session.get('language', 'en'), now_local(), now_local(), projects.current()))
            target_id = cursor.lastrowid
        else:
            target_id = int(target_value)
            cursor.execute("SELECT id FROM experiments WHERE id=%s AND status='completed' AND project_id=%s", (target_id, projects.current()))
            if not cursor.fetchone():
                raise ValueError('invalid target')
        cursor.execute('SELECT normalized_url FROM experiment_results WHERE experiment_id=%s', (target_id,))
        existing = {row['normalized_url'] for row in cursor.fetchall()}
        for source in sources:
            normalized = normalize_url(source.get('url'))
            if normalized in existing:
                continue
            cloned_id = clone_result(cursor, source, target_id, 'composed')
            existing.add(normalized)
            added_rows.append({
                'id': cloned_id, 'url': source.get('url'), 'normalized_url': normalized,
                'display_name': source.get('display_name') or source.get('url'), 'status': source.get('status'),
                'axe_violations': project_wcag(source).get('axe_violations'),
                'lighthouse_score': source.get('lighthouse_score'),
                'evaluated_at': str(source.get('evaluated_at') or source.get('created_at') or ''),
                'provenance': 'composed',
            })
        if added_rows:
            cursor.execute('SELECT url FROM experiment_results WHERE experiment_id=%s ORDER BY id', (target_id,))
            cursor.execute("""UPDATE experiments SET urls=%s, experiment_origin='composed',
                evaluation_signature=NULL, completed_at=%s WHERE id=%s""",
                ('\n'.join(row['url'] for row in cursor.fetchall()), now_local(), target_id))
        conn.commit()
    except Exception:
        current_app.logger.exception('Combining evaluations failed')
        conn.rollback()
        return refuse(_('The selected results could not be combined.'), 500, 'danger')
    _close(cursor, conn)
    if ajax:
        return jsonify({'ok': True, 'target_id': target_id, 'added': len(added_rows), 'results': added_rows})
    if added_rows:
        flash(_('%(count)s stored URL result(s) were added.', count=len(added_rows)), 'success')
    else:
        flash(_('No results were added because every selected URL already exists in the destination experiment.'), 'warning')
    return redirect(url_for('experiments.experiment_report', experiment_id=target_id))


def _result_files(row):
    """Every file a result owns: artifacts and the evidence beside its capture."""
    paths = [row[column] for column in ARTIFACT_COLUMNS if row.get(column)]
    screenshot = row.get('screenshot_path')
    if screenshot:
        paths += [screenshot + suffix for suffix in EVIDENCE_SUFFIXES]
        directory, name = os.path.split(screenshot)
        if os.path.isdir(directory):
            paths += [os.path.join(directory, item) for item in os.listdir(directory)
                      if item.startswith(name + '.segment-')]
    if row.get('source_snapshot_path'):
        from accessibility_taxonomy.inventory import sidecar_path
        paths.append(str(sidecar_path(row['source_snapshot_path'])))
    return paths


def remove_files(paths, experiment_id):
    root = os.path.realpath(f'/results/raw/experiment_{experiment_id}')
    for path in paths:
        resolved = os.path.realpath(path)
        if resolved.startswith(root + os.sep) and os.path.isfile(resolved):
            try:
                os.remove(resolved)
            except OSError:
                pass


@platform_bp.post('/experiments/<int:experiment_id>/urls/remove')
def remove_experiment_urls(experiment_id):
    try:
        selected_ids = sorted({int(value) for value in request.form.getlist('result_ids')})
    except (TypeError, ValueError):
        selected_ids = []
    back = redirect(url_for('platform.compose', target=experiment_id))
    if not selected_ids:
        flash(_('Select at least one URL result.'), 'warning')
        return back
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        cursor.execute('SELECT id, status FROM experiments WHERE id=%s FOR UPDATE', (experiment_id,))
        experiment = cursor.fetchone()
        if not experiment:
            flash(_('The requested evaluation experiment does not exist.'), 'warning')
            return redirect(url_for('experiments.experiments'))
        if experiment['status'] in {'queued', 'running'}:
            flash(_('URL results cannot be removed while an experiment is running.'), 'warning')
            return back
        placeholders = ','.join(['%s'] * len(selected_ids))
        cursor.execute(f"""SELECT id, {', '.join(ARTIFACT_COLUMNS)} FROM experiment_results
            WHERE experiment_id=%s AND id IN ({placeholders})""", [experiment_id, *selected_ids])
        selected = cursor.fetchall()
        if not selected:
            flash(_('The selected URL results are no longer available.'), 'warning')
            return back
        ids = [row['id'] for row in selected]
        id_marks = ','.join(['%s'] * len(ids))
        # A remediation run replays its source page: never orphan it.
        cursor.execute(f'SELECT id FROM remediation_runs WHERE source_result_id IN ({id_marks}) ORDER BY id LIMIT 10', ids)
        dependent = [f"#{row['id']}" for row in cursor.fetchall()]
        if dependent:
            flash(_('The selected pages cannot be removed: remediation run(s) %(runs)s use them. Delete those runs first.',
                    runs=', '.join(dependent)), 'warning')
            return back
        cursor.execute('SELECT COUNT(*) AS total FROM experiment_results WHERE experiment_id=%s', (experiment_id,))
        everything = len(selected) >= cursor.fetchone()['total']
        if everything:
            cursor.execute('DELETE FROM experiment_results WHERE experiment_id=%s', (experiment_id,))
            cursor.execute('DELETE FROM experiment_environment WHERE experiment_id=%s', (experiment_id,))
            cursor.execute('DELETE FROM tranco_samples WHERE experiment_id=%s', (experiment_id,))
            cursor.execute('DELETE FROM experiments WHERE id=%s', (experiment_id,))
        else:
            cursor.execute(f'DELETE FROM experiment_results WHERE experiment_id=%s AND id IN ({id_marks})', [experiment_id, *ids])
            cursor.execute('SELECT url FROM experiment_results WHERE experiment_id=%s ORDER BY id', (experiment_id,))
            cursor.execute('UPDATE experiments SET urls=%s, evaluation_signature=NULL WHERE id=%s',
                           ('\n'.join(row['url'] for row in cursor.fetchall()), experiment_id))
        conn.commit()
    finally:
        _close(cursor, conn)
    remove_files([path for row in selected for path in _result_files(row)], experiment_id)
    if everything:
        flash(_('Every URL was removed, so evaluation #%(id)s was deleted.', id=experiment_id), 'success')
        return redirect(url_for('experiments.experiments'))
    flash(_('%(count)s URL result(s) were removed.', count=len(selected)), 'success')
    return back


@platform_bp.route('/experiments/import', methods=['GET', 'POST'])
def import_evaluation():
    if request.method == 'GET':
        return render_template('import.html')
    upload = request.files.get('experiment_file')
    title = request.form.get('import_title', '').strip()[:MAX_EVALUATION_NAME]
    if not upload:
        flash(_('Select an exported .warp experiment file.'), 'warning')
        return redirect(url_for('platform.import_evaluation'))
    package = None
    try:
        if not (upload.filename or '').lower().endswith('.warp'):
            raise ValueError('invalid extension')
        package = zipfile.ZipFile(upload.stream)
        if 'remediation.json' in package.namelist():
            from remediation_portability import import_package, validate_package
            payload = validate_package(package)
            conn = get_connection()
            try:
                ids = import_package(conn, package, payload, now_local(), title)
            finally:
                conn.close()
                package.close()
            flash(_('Remediation evidence imported. No models or evaluators were executed; costs are historical.'), 'success')
            return redirect(url_for('remediation.run_detail', run_id=ids[0]) if len(ids) == 1 else url_for('remediation.runs'))
        members = [item for item in package.infolist() if not item.is_dir()]
        names = {item.filename for item in members}
        if ('experiment.json' not in names or len(names) != len(members) or any(
                name.startswith('/') or '..' in name.replace('\\', '/').split('/') or
                (name != 'experiment.json' and not name.startswith(('dataset/', 'artifacts/')))
                for name in names)):
            raise ValueError('invalid package')
        if package.getinfo('experiment.json').file_size > 64 * 1024**2 or len(members) > 100_001:
            raise ValueError('package limits exceeded')
        payload = json.loads(package.read('experiment.json').decode('utf-8'))
        if payload.get('dataset'):
            package.close()
            flash(_('This package holds a local HTML dataset; this platform acquires live URLs and Tranco samples only.'), 'warning')
            return redirect(url_for('platform.import_evaluation'))
        imported_results = validate_portable_payload(payload)
        validate_archive_artifacts(payload, package)
    except Exception:
        if package is not None:
            package.close()
        flash(_('The selected file is not a supported experiment export.'), 'danger')
        return redirect(url_for('platform.import_evaluation'))

    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    target_id = None
    try:
        metadata = payload.get('experiment') or {}
        tranco = payload.get('tranco_sample') if isinstance(payload.get('tranco_sample'), dict) else None
        cursor.execute("""INSERT INTO experiments (
                title, urls, include_semantic, axe_standard, axe_include_best_practices,
                reuse_cached_results, experiment_origin, source_type, resource_policy, language, status,
                created_at, completed_at, project_id
            ) VALUES (%s,'',FALSE,%s,%s,FALSE,'imported',%s,'external',%s,'completed',%s,%s,%s)""",
            (title or f"{metadata.get('title') or 'Imported evaluation'} (import)"[:MAX_EVALUATION_NAME],
             metadata.get('axe_standard') or 'mixed',
             bool(metadata.get('axe_include_best_practices')), 'tranco' if tranco else 'url',
             session.get('language', 'en'), now_local(), now_local(), projects.current()))
        target_id = cursor.lastrowid
        if tranco:
            cursor.execute("""INSERT INTO tranco_samples (experiment_id, list_id, list_sha256, source_filename,
                    frame_size, sampling_seed, sample_per_stratum, reserve_per_stratum, strata, candidates, created_at)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                (target_id, tranco.get('list_id'), tranco.get('list_sha256'), tranco.get('source_filename'),
                 tranco.get('frame_size'), tranco.get('sampling_seed'), tranco.get('sample_per_stratum'),
                 tranco.get('reserve_per_stratum'),
                 *(value if isinstance(value, str) else json.dumps(value or [])
                   for value in (tranco.get('strata'), tranco.get('candidates'))), now_local()))
        seen = set()
        for entry in imported_results:
            source = dict(entry.get('data') or {})
            source.pop('dataset_observation_id', None)
            normalized = normalize_url(source.get('url'))
            if not normalized or normalized in seen:
                continue
            source = decode_artifacts(source, entry.get('artifacts'), target_id, archive=package)
            decode_evidence(source, entry, package)
            clone_result(cursor, source, target_id, 'imported', copy_files=False)
            seen.add(normalized)
        cursor.execute('SHOW COLUMNS FROM experiment_environment')
        columns_known = {row['Field'] for row in cursor.fetchall()}
        for environment in payload.get('environment') or []:
            columns = [key for key in environment if key in columns_known and key not in {'id', 'experiment_id'}]
            if columns:
                cursor.execute(
                    f"INSERT INTO experiment_environment (`experiment_id`, {', '.join(f'`{c}`' for c in columns)}) "
                    f"VALUES (%s, {', '.join(['%s'] * len(columns))})",
                    [target_id, *[environment.get(column) for column in columns]])
        cursor.execute('SELECT url FROM experiment_results WHERE experiment_id=%s ORDER BY id', (target_id,))
        rows = cursor.fetchall()
        original = [value.strip() for value in str(metadata.get('urls') or '').splitlines() if value.strip()]
        urls = '\n'.join(original) if {normalize_url(v) for v in original} == {normalize_url(r['url']) for r in rows} \
            else '\n'.join(row['url'] for row in rows)
        cursor.execute('UPDATE experiments SET urls=%s, evaluation_signature=NULL WHERE id=%s', (urls, target_id))
        conn.commit()
    except Exception:
        current_app.logger.exception('Portable evaluation import failed')
        conn.rollback()
        if target_id is not None:
            directory = os.path.realpath(f'/results/raw/experiment_{target_id}')
            if os.path.isdir(directory):
                remove_files([os.path.join(directory, name) for name in os.listdir(directory)], target_id)
        flash(_('The experiment could not be imported.'), 'danger')
        return redirect(url_for('platform.import_evaluation'))
    finally:
        _close(cursor, conn)
        package.close()
    flash(_('Evaluation imported with its frozen evidence: %(count)s page(s). Nothing was executed.', count=len(rows)), 'success')
    return redirect(url_for('experiments.experiment_report', experiment_id=target_id))


@platform_bp.get('/experiments/<int:experiment_id>/warp')
def export_evaluation(experiment_id):
    """Portable .warp (v4): results, artifacts and frozen evidence, streamed."""
    from flask import Response
    from result_portability import json_value
    from warp_export import archive_chunks
    conn = get_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        cursor.execute('SELECT * FROM experiments WHERE id=%s', (experiment_id,))
        experiment = cursor.fetchone()
        if not experiment:
            flash(_('The requested evaluation experiment does not exist.'), 'warning')
            return redirect(url_for('experiments.experiments'))
        cursor.execute('SELECT * FROM experiment_environment WHERE experiment_id=%s ORDER BY id', (experiment_id,))
        environment = cursor.fetchall()
        cursor.execute('SELECT * FROM experiment_results WHERE experiment_id=%s ORDER BY id', (experiment_id,))
        results = cursor.fetchall()
        cursor.execute('SELECT * FROM tranco_samples WHERE experiment_id=%s', (experiment_id,))
        tranco = cursor.fetchone()
    finally:
        _close(cursor, conn)
    payload = {
        'format': 'warp-experiment', 'version': 4, 'exported_at': now_local().isoformat(),
        'experiment': {key: json_value(value) for key, value in experiment.items()},
        'environment': [{key: json_value(value) for key, value in row.items()} for row in environment],
    }
    if tranco:
        payload['tranco_sample'] = {key: json_value(value) for key, value in tranco.items()
                                    if key not in {'id', 'experiment_id'}}
    return Response(archive_chunks(payload, results), mimetype='application/vnd.warp+zip',
                    headers={'Content-Disposition': f'attachment; filename="evaluation-{experiment_id}.warp"',
                             'Cache-Control': 'no-store', 'X-Accel-Buffering': 'no'})
