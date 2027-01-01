"""Projects: folders that keep the evaluations, remediations and analytics of each study apart.

The project is part of every address: /p/<id>/evaluations is the evaluation list of that project.
A WSGI step moves the prefix to SCRIPT_NAME, so url_for keeps it in every link without changing
the routes, and two projects can be open in two tabs.

An evaluation belongs to one project. A remediation run has no project of its own: it belongs to
the project of the evaluation that holds its original page, so the two can never be separated.
Stored results stay reusable between projects; a reused result is copied into the new evaluation.
"""
import re

from flask import abort, current_app, has_request_context, redirect, request, session
from werkzeug.urls import iri_to_uri

GENERAL = 1  # First project of a new installation, for work outside a study. It can be deleted.
MAX_NAME, MAX_DESCRIPTION = 120, 300
_PREFIX = re.compile(r'^/p/([0-9]{1,9})(?=/|$)')
_KEY = 'a11yresearch.project'
FINISHED = "('accepted','completed_with_warnings','completed')"

# Pages whose project is decided by the record they show.
_OWNERS = {
    'experiment_id': 'SELECT project_id FROM experiments WHERE id=%s',
    'run_id': """SELECT e.project_id FROM remediation_runs rr JOIN experiment_results r ON r.id=rr.source_result_id
                 JOIN experiments e ON e.id=r.experiment_id WHERE rr.id=%s""",
    'comparison_id': 'SELECT project_id FROM comparison_studies WHERE id=%s',
    'result_id': 'SELECT e.project_id FROM experiment_results r JOIN experiments e ON e.id=r.experiment_id WHERE r.id=%s',
}
_RECORD_PAGES = {'experiments.experiment_report', 'experiments.experiment_report_loading',
                 'remediation.run_detail', 'platform.comparison_detail', 'workspace.preparing'}
_OTHER_PAGES = {'projects.index', 'experiments.configuration', 'components.skills',
                'components.tools', 'components.agents'}


class ProjectPrefix:
    def __init__(self, application):
        self.application = application

    def __call__(self, environ, start_response):
        match = _PREFIX.match(environ.get('PATH_INFO', ''))
        if match:
            environ[_KEY] = int(match[1])
            environ['SCRIPT_NAME'] = environ.get('SCRIPT_NAME', '') + match[0]
            environ['PATH_INFO'] = environ['PATH_INFO'][match.end():] or '/'
        return self.application(environ, start_response)


def current():
    """Project of this request; General outside a request or without a prefix."""
    return (request.environ.get(_KEY) if has_request_context() else None) or GENERAL


def _query(sql, values=(), one=False):
    from database import get_connection
    connection = get_connection()
    cursor = connection.cursor(dictionary=True)
    try:
        cursor.execute(sql, values)
        return cursor.fetchone() if one else cursor.fetchall()
    finally:
        cursor.close()
        connection.close()


def every():
    return _query('SELECT * FROM projects ORDER BY id=%s,name', (GENERAL,))


def fallback(besides=None):
    """Project to show when none is open: General, or another one."""
    rows = sorted((row for row in every() if row['id'] != besides),
                  key=lambda row: row['id'] != GENERAL)
    return rows[0]['id'] if rows else GENERAL


def choices():
    """Projects offered by the extension."""
    return [{'id': row['id'], 'name': row['name']} for row in every()]


def default_choice(available):
    """Project for work that names none: General, or the only one. Otherwise somebody has to choose."""
    if any(project['id'] == GENERAL for project in available):
        return GENERAL
    return available[0]['id'] if len(available) == 1 else None


def use(identity):
    """Store what this request creates in that project."""
    request.environ[_KEY] = identity


def _active():
    return not current_app.config.get('TESTING') or current_app.config.get('PROJECTS')


def _pages():
    from navigation import NAVIGATION
    return {endpoint for endpoint, _label in NAVIGATION} | _RECORD_PAGES | _OTHER_PAGES


def _owner():
    """Project of the record in the address, or None."""
    arguments = request.view_args or {}
    if request.endpoint == 'workspace.preparing':
        from harness.store import Store
        try:
            record = Store(current_app.config.get('HARNESS_ROOT')).get(arguments['ident'])
        except KeyError:
            return None
        arguments = {'experiment_id': record['data'].get('experiment_id')}
    for name, sql in _OWNERS.items():
        if arguments.get(name) is not None:
            return (_query(sql, (arguments[name],), one=True) or {}).get('project_id')
    return None


def _last_used():
    last = session.get('project_id')
    return last if last in {row['id'] for row in choices()} else fallback()


def open_project():
    """Show every page under its project; an address without one opens the last project used."""
    if not _active() or not request.endpoint:
        return None
    chosen = request.environ.get(_KEY)
    known = None
    if chosen and request.endpoint != 'static':
        known = {row['id'] for row in every()}
        if chosen not in known:
            abort(404)
    owner = _owner() if request.endpoint != 'static' else None
    if request.method not in ('GET', 'HEAD') or request.endpoint not in _pages():
        # Data and actions are never redirected: a record of another project does not exist here.
        if chosen and owner and owner != chosen:
            abort(404)
        # The extension names its project; any other action without one uses the last project used.
        if chosen is None and request.method == 'POST' and request.blueprint != 'extension_api':
            use(_last_used())
        return None
    target = owner or chosen
    if target is None:
        target = _last_used()
    if target != chosen:
        query = request.query_string.decode('ascii', 'ignore')
        return redirect(iri_to_uri(f'/p/{target}{request.path}') + ('?' + query if query else ''))
    if session.get('project_id') != chosen:
        session['project_id'] = chosen
    return None


def shared_context():
    if not _active():
        return {'current_project': None, 'project_choices': [], 'project_page': False}
    from navigation import SHARED_GROUPS, SIDEBAR
    shared = {name for group, items in SIDEBAR if group in SHARED_GROUPS
              for endpoint, _label, _icon, also in items for name in (endpoint, *also)}
    rows = every()
    identity = current()
    # Switching keeps the list that is open; a single record belongs to one project only.
    path = request.path if request.endpoint in _pages() and not request.view_args else '/'
    return {'current_project': next((row for row in rows if row['id'] == identity), None),
            'shared_groups': SHARED_GROUPS,
            'project_page': request.endpoint not in shared | _OTHER_PAGES,
            'project_choices': [dict(row, href=iri_to_uri(f"/p/{row['id']}{path}"))
                                for row in rows]}


def install(app):
    app.wsgi_app = ProjectPrefix(app.wsgi_app)
    app.before_request(open_project)
    app.context_processor(shared_context)


def ensure_schema(cursor, ensure_column):
    cursor.execute("""CREATE TABLE IF NOT EXISTS projects (
        id INT AUTO_INCREMENT PRIMARY KEY,
        name VARCHAR(120) NOT NULL UNIQUE,
        description VARCHAR(300) NULL,
        created_at DATETIME NOT NULL
    )""")
    # Only a new installation: a General that the user deleted stays deleted.
    cursor.execute("""INSERT INTO projects (id,name,created_at) SELECT %s,'General',NOW() FROM DUAL
        WHERE NOT EXISTS (SELECT 1 FROM projects)""", (GENERAL,))
    # The default keeps any insertion that names no project visible in General.
    for table in ('experiments', 'comparison_studies'):
        ensure_column(cursor, table, 'project_id', f'INT NOT NULL DEFAULT {GENERAL}, ADD INDEX idx_{table}_project (project_id)')
    ensure_column(cursor, 'url_category_jobs', 'project_id', 'INT NULL')


def overview(cursor):
    """Every project with the totals of its card. Axe and IBM cover finished, measured runs."""
    cursor.execute('SELECT * FROM projects ORDER BY id=%s,name', (GENERAL,))
    rows = cursor.fetchall()
    cursor.execute("""SELECT e.project_id,COUNT(DISTINCT e.id) evaluations,
        COALESCE(SUM(r.cost_incurred_usd),0) evaluation_cost
        FROM experiments e LEFT JOIN experiment_results r ON r.experiment_id=e.id GROUP BY e.project_id""")
    evaluations = {row['project_id']: row for row in cursor.fetchall()}
    cursor.execute('SELECT project_id,COUNT(*) comparisons FROM comparison_studies GROUP BY project_id')
    comparisons = {row['project_id']: row['comparisons'] for row in cursor.fetchall()}
    cursor.execute(f"""SELECT e.project_id,COUNT(*) runs,SUM(rr.status IN ('queued','running')) active,
        SUM(CASE WHEN rr.import_provenance_json IS NULL THEN rr.total_cost_usd ELSE 0 END) cost,
        SUM(CASE WHEN rr.status IN {FINISHED} THEN COALESCE(rr.baseline_axe,r.axe_wcag_violations) END) axe_original,
        SUM(CASE WHEN rr.status IN {FINISHED} THEN COALESCE(i.axe_wcag_violations,rr.baseline_axe,r.axe_wcag_violations) END) axe_result,
        SUM(CASE WHEN rr.status IN {FINISHED} THEN COALESCE(rr.baseline_ibm,r.ibm_violations) END) ibm_original,
        SUM(CASE WHEN rr.status IN {FINISHED} THEN COALESCE(i.ibm_violations,rr.baseline_ibm,r.ibm_violations) END) ibm_result
        FROM remediation_runs rr JOIN experiment_results r ON r.id=rr.source_result_id
        JOIN experiments e ON e.id=r.experiment_id
        LEFT JOIN remediation_iterations i ON i.id=rr.accepted_iteration_id GROUP BY e.project_id""")
    runs = {row['project_id']: row for row in cursor.fetchall()}
    for row in rows:
        measured = runs.get(row['id'], {})
        stored = evaluations.get(row['id'], {})
        row.update(evaluations=stored.get('evaluations', 0), comparisons=comparisons.get(row['id'], 0),
                   runs=measured.get('runs', 0), active=int(measured.get('active') or 0),
                   cost=float(measured.get('cost') or 0) + float(stored.get('evaluation_cost') or 0))
        for key in ('axe_original', 'axe_result', 'ibm_original', 'ibm_result'):
            row[key] = None if measured.get(key) is None else int(measured[key])
    return rows
