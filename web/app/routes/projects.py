"""Project list and its actions: create, rename, delete, export and move evaluations."""
import csv
from io import StringIO

from flask import Blueprint, Response, flash, redirect, render_template, request, url_for
from flask_babel import gettext as _
from mysql.connector import IntegrityError

import projects
from database import get_connection

projects_bp = Blueprint('projects', __name__)


@projects_bp.before_request
def _protect():
    if request.method == 'POST':
        from harness.routes import protect
        protect()


def _home(identity):
    return redirect(f'/p/{identity}/projects')


def _fields():
    name = ' '.join(request.form.get('name', '').split())
    description = ' '.join(request.form.get('description', '').split())
    if not name or len(name) > projects.MAX_NAME:
        raise ValueError(_('Use a name between 1 and %(count)s characters.', count=projects.MAX_NAME))
    if len(description) > projects.MAX_DESCRIPTION:
        raise ValueError(_('Use a description of at most %(count)s characters.', count=projects.MAX_DESCRIPTION))
    return name, description or None


def _write(sql, values):
    """(affected rows, new id) of one statement."""
    connection = get_connection()
    cursor = connection.cursor()
    try:
        cursor.execute(sql, values)
        connection.commit()
        return cursor.rowcount, cursor.lastrowid
    except Exception:
        connection.rollback()
        raise
    finally:
        cursor.close()
        connection.close()


@projects_bp.get('/projects')
def index():
    connection = get_connection()
    cursor = connection.cursor(dictionary=True)
    try:
        rows = projects.overview(cursor)
    finally:
        cursor.close()
        connection.close()
    return render_template('projects.html', projects=rows,
                           max_name=projects.MAX_NAME, max_description=projects.MAX_DESCRIPTION)


@projects_bp.post('/projects')
def create():
    try:
        name, description = _fields()
        _count, identity = _write('INSERT INTO projects (name,description,created_at) VALUES (%s,%s,NOW())',
                                  (name, description))
    except ValueError as error:
        flash(str(error), 'warning')
        return _home(projects.current())
    except IntegrityError:
        flash(_('Another project already has that name.'), 'warning')
        return _home(projects.current())
    flash(_('Project created: %(name)s. What you launch from here is stored in it.', name=name), 'success')
    return redirect(f'/p/{identity}/')


@projects_bp.post('/projects/<int:project_id>/edit')
def edit(project_id):
    try:
        name, description = _fields()
        _write('UPDATE projects SET name=%s,description=%s WHERE id=%s', (name, description, project_id))
    except ValueError as error:
        flash(str(error), 'warning')
    except IntegrityError:
        flash(_('Another project already has that name.'), 'warning')
    else:
        flash(_('Project updated.'), 'success')
    return _home(projects.current())


def _contents(project_id):
    """Name, records and active work of a project, or None when it does not exist."""
    connection = get_connection()
    cursor = connection.cursor(dictionary=True)
    try:
        cursor.execute('SELECT name FROM projects WHERE id=%s', (project_id,))
        project = cursor.fetchone()
        if not project:
            return None
        cursor.execute('SELECT id,status FROM experiments WHERE project_id=%s ORDER BY id DESC', (project_id,))
        evaluations = cursor.fetchall()
        cursor.execute("""SELECT COUNT(*) total FROM remediation_runs rr JOIN experiment_results r ON r.id=rr.source_result_id
            JOIN experiments e ON e.id=r.experiment_id WHERE e.project_id=%s AND rr.status IN ('queued','running')""", (project_id,))
        active = cursor.fetchone()['total'] + sum(row['status'] in ('queued', 'running') for row in evaluations)
        return {'name': project['name'], 'evaluations': [row['id'] for row in evaluations], 'active': active}
    finally:
        cursor.close()
        connection.close()


@projects_bp.post('/projects/<int:project_id>/delete')
def delete(project_id):
    """Delete a project with everything it holds, once its name is written as confirmation."""
    from routes.experiments import delete_experiment_records
    here = projects.current()
    found = _contents(project_id)
    refusal = None
    if not found:
        refusal = _('That project is not available.')
    elif ' '.join(request.form.get('confirmation', '').split()) != found['name']:
        refusal = _('Nothing was deleted: the name written does not match the project.')
    elif found['active']:
        refusal = _('This project has work queued or running. Wait for it to finish, then delete the project.')
    elif all(row['id'] == project_id for row in projects.every()):
        refusal = _('This is the only project. Create another one before deleting it.')
    if refusal:
        flash(refusal, 'warning')
        return _home(here)
    for identity in found['evaluations']:
        category, message = delete_experiment_records(identity)
        # Deleting one evaluation can remove another: a launch copy goes with its last run.
        if category != 'success' and _exists(identity):
            flash(_('The project was not deleted completely: %(reason)s', reason=message), category)
            return _home(here)
    _write('DELETE FROM comparison_studies WHERE project_id=%s', (project_id,))
    changed, _identity = _write("""DELETE FROM projects WHERE id=%s
        AND NOT EXISTS (SELECT 1 FROM experiments WHERE project_id=%s)""", (project_id, project_id))
    flash(_('Project deleted.') if changed else _('New work arrived while the project was being deleted. Try again.'),
          'success' if changed else 'warning')
    return _home(projects.fallback(project_id) if changed and here == project_id else here)


def _exists(experiment_id):
    connection = get_connection()
    cursor = connection.cursor()
    try:
        cursor.execute('SELECT 1 FROM experiments WHERE id=%s', (experiment_id,))
        return cursor.fetchone() is not None
    finally:
        cursor.close()
        connection.close()


@projects_bp.post('/projects/<int:project_id>/receive')
def receive(project_id):
    """Move the selected evaluations of the open project here, with their remediation runs."""
    from routes.experiments import selected_experiment_ids
    identities = selected_experiment_ids()
    destination = next((row for row in projects.every() if row['id'] == project_id), None)
    back = redirect(url_for('experiments.experiments'))
    if not identities or not destination:
        flash(_('Select at least one evaluation.') if destination else _('That project is not available.'), 'warning')
        return back
    marks = ','.join(['%s'] * len(identities))
    moved, _identity = _write(f'UPDATE experiments SET project_id=%s WHERE project_id=%s AND id IN ({marks})',
                              (project_id, projects.current(), *identities))
    flash(_('%(count)s evaluation(s) moved to %(name)s, with their remediation runs.',
            count=moved, name=destination['name']), 'success')
    return back


@projects_bp.get('/projects/<int:project_id>/results.csv')
def export(project_id):
    """One row per remediation run: the original page and the retained result."""
    connection = get_connection()
    cursor = connection.cursor(dictionary=True)
    try:
        cursor.execute("""SELECT rr.id run_id,r.url,e.id evaluation_id,e.title evaluation,rr.status,
            rr.generator_model model,JSON_UNQUOTE(JSON_EXTRACT(rr.model_config_json,'$.policy')) strategy,
            COALESCE(rr.baseline_axe,r.axe_wcag_violations) axe_original,
            COALESCE(i.axe_wcag_violations,rr.baseline_axe,r.axe_wcag_violations) axe_result,
            COALESCE(rr.baseline_ibm,r.ibm_violations) ibm_original,
            COALESCE(i.ibm_violations,rr.baseline_ibm,r.ibm_violations) ibm_result,
            COALESCE(rr.baseline_lighthouse,r.lighthouse_score) lighthouse_original,
            COALESCE(i.lighthouse_score,rr.baseline_lighthouse,r.lighthouse_score) lighthouse_result,
            rr.total_cost_usd cost_usd,rr.execution_seconds seconds,rr.completed_at
            FROM remediation_runs rr JOIN experiment_results r ON r.id=rr.source_result_id
            JOIN experiments e ON e.id=r.experiment_id
            LEFT JOIN remediation_iterations i ON i.id=rr.accepted_iteration_id
            WHERE e.project_id=%s ORDER BY rr.id""", (project_id,))
        columns = [column[0] for column in cursor.description]
        rows = cursor.fetchall()
    finally:
        cursor.close()
        connection.close()
    output = StringIO()
    writer = csv.DictWriter(output, fieldnames=columns)
    writer.writeheader()
    writer.writerows(rows)
    return Response(output.getvalue(), mimetype='text/csv',
                    headers={'Content-Disposition': f'attachment; filename="project-{project_id}-results.csv"'})
