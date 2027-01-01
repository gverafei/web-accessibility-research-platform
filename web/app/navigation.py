"""Logical navigation for the task-focused harness interface."""
from flask import request, url_for
from flask_babel import gettext as _



def breadcrumbs():
    endpoint = request.endpoint
    catalogs = {'taxonomy.index': 'Taxonomy', 'components.skills': 'Skills',
                'components.tools': 'Tools', 'components.agents': 'Agents'}
    if endpoint == 'projects.index':
        return [{'label': _('Projects')}]
    if endpoint in catalogs:
        return [{'label': _('Catalogs'), 'url': url_for('taxonomy.index')}, {'label': _(catalogs[endpoint])}]
    for name,label in NAVIGATION:
        if endpoint==name:
            return [{'label':_(label)}]
    if endpoint == 'workspace.preparing':
        return [{'label': _('Remediation runs'), 'url': url_for('remediation.runs')},
                {'label': _('Remediation in progress')}]
    if endpoint=='remediation.run_detail':
        return [{'label':_('Remediation runs'),'url':url_for('remediation.runs')},
                {'label':_('Execution #%(id)s',id=request.view_args['run_id'])}]
    if endpoint in ('experiments.experiment_report','experiments.experiment_report_loading'):
        return [{'label':_('Evaluations'),'url':url_for('experiments.experiments')},
                {'label':_('Evaluation #%(id)s',id=request.view_args['experiment_id'])}]
    if endpoint=='platform.comparison_detail':
        return [{'label':_('Comparisons'),'url':url_for('platform.comparisons')},
                {'label':_('Comparison #%(id)s',id=request.view_args['comparison_id'])}]
    return [{'label':_('Page')}]


# Sidebar groups (endpoint, label, icon path, endpoints that also mark it active).
ICONS = {
    'projects': 'M3 6a2 2 0 0 1 2-2h4l2 3h8a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6Z',
    'start': 'M4 19h16M6 16l9-9 3 3-9 9H6v-3ZM14 8l3 3',
    'acquire': 'M12 5v14M5 12h14',
    'combine': 'M8 7h11l-3-3M16 17H5l3 3M19 7l-3 3M5 17l3-3',
    'import': 'M12 4v11m0 0-4-4m4 4 4-4M5 20h14',
    'compare': 'M5 5v14M19 5v14M5 8h7M12 16h7M9 5l3 3-3 3M15 13l-3 3 3 3',
    'urls': 'M10 14a4 4 0 0 0 6 0l3-3a4 4 0 0 0-6-6l-1 1M14 10a4 4 0 0 0-6 0l-3 3a4 4 0 0 0 6 6l1-1',
    'runs': 'M4 6h16M4 12h16M4 18h16M7 6h.01M7 12h.01M7 18h.01',
    'captures': 'M5 4h14v16H5zM8 8h8M8 12h8M8 16h5',
    'activity': 'M4 13h6V4H4v9Zm10 7h6V11h-6v9ZM4 20h6v-3H4v3Zm10-13h6V4h-6v3Z',
    'rag': 'M12 5v15M3 4h5a4 4 0 0 1 4 2 4 4 0 0 1 4-2h5v15h-5a4 4 0 0 0-4 2 4 4 0 0 0-4-2H3Z',
    'taxonomy': 'M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM16.5 13v7M13 16.5h7',
    'models': 'M12 3 4 7.5v9L12 21l8-4.5v-9L12 3ZM4 7.5l8 4.5 8-4.5M12 12v9',
    'skills': 'M12 3l2.6 5.3 5.9.9-4.3 4.1 1 5.8L12 16.4 6.8 19.1l1-5.8L3.5 9.2l5.9-.9L12 3Z',
    'tools': 'M14.7 6.3a4 4 0 0 0-5.4 5.1L3 17.7 6.3 21l6.3-6.3a4 4 0 0 0 5.1-5.4l-2.6 2.6-2.4-.6-.6-2.4 2.6-2.6Z',
    'agents': 'M9 4h6v4H9zM5 8h14v10a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V8ZM9 13h.01M15 13h.01M9.5 16.5h5',
    'configuration': 'M4 6h10M18 6h2M4 12h4M12 12h8M4 18h12M20 18h0M16 4v4M10 10v4M18 16v4',
}
SIDEBAR = (
    ('Evaluation', (
        ('experiments.index', 'Dashboard', 'activity', ()),
        ('platform.new_acquisition', 'New acquisition', 'acquire', ()),
        ('experiments.experiments', 'Evaluations', 'captures',
         ('experiments.experiment_report', 'experiments.experiment_report_loading')),
        ('platform.compose', 'Combine evaluations', 'combine', ()),
        ('platform.import_evaluation', 'Import', 'import', ()),
    )),
    ('Remediation', (
        ('workspace.launch', 'New remediation', 'start', ('workspace.preparing',)),
        ('remediation.runs', 'Remediation runs', 'runs', ('remediation.run_detail',)),
        ('platform.comparisons', 'Comparisons', 'compare', ('platform.comparison_detail',)),
    )),
    ('Data', (
        ('platform.manage_urls', 'Manage URLs', 'urls', ()),
    )),
    ('Knowledge', (
        ('rag_maintenance.examples', 'RAG-ACT', 'rag', ()),
        ('taxonomy.index', 'Catalogs', 'taxonomy',
         ('components.skills', 'components.tools', 'components.agents')),
    )),
    ('System', (
        ('components.models', 'Models', 'models', ()),
        ('harness.configuration', 'Configuration', 'configuration', ()),
    )),
)

# Groups that show the same content in every project; the others belong to the open one.
SHARED_GROUPS = ('Knowledge', 'System')

# Command menu (Ctrl+K) and breadcrumbs follow the sidebar order.
NAVIGATION = tuple((endpoint, label) for group, items in SIDEBAR for endpoint, label, *rest in items)
