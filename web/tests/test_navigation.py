import unittest
from unittest.mock import patch
from bs4 import BeautifulSoup
from flask import render_template, session
from main import app
from navigation import breadcrumbs, NAVIGATION


class NavigationTests(unittest.TestCase):
    def test_sidebar_follows_softwarex_menus_without_removed_features(self):
        with app.test_request_context('/'),patch('main.get_settings',return_value={}):
            page=BeautifulSoup(render_template('base.html'),'html.parser')
        self.assertIsNotNone(page.select_one('aside.app-sidebar#appSidebar'))
        self.assertIsNone(page.select_one('#commandDock'))
        self.assertIsNone(page.select_one('#commandMenu'))
        sidebar=[a['href'] for a in page.select('.sidebar-nav a')]
        self.assertEqual(sidebar[-1],'/harness/configuration')
        self.assertEqual(sidebar[:5],['/','/acquisition/new','/evaluations','/experiments/compose','/experiments/import'])
        self.assertTrue({'/','/remediation/launch','/remediation/','/comparisons','/urls','/models','/taxonomy','/rag-act'}<=set(sidebar))
        self.assertFalse({'/skills','/tools','/agents'} & set(sidebar))  # tabs of Catalogs
        self.assertFalse(set(sidebar) & {'/remediation/templates','/about','/interventions','/harness/reviews'})
        self.assertEqual(page.select_one('.sidebar-link.active')['href'],'/')

    def test_breadcrumbs_follow_real_capture_and_execution_routes(self):
        for path,labels in {
            '/':['Dashboard'],'/analytics':['Dashboard'],'/remediation/launch':['New remediation'],'/evaluations':['Evaluations'],
            '/remediation/':['Remediation runs'],'/remediation/1297':['Remediation runs','Execution #1297'],
            '/experiments/474':['Evaluations','Evaluation #474'],'/comparisons':['Comparisons'],
            '/harness/configuration':['Configuration'],'/skills':['Catalogs','Skills'],'/taxonomy':['Catalogs','Taxonomy'],
        }.items():
            with self.subTest(path=path),app.test_request_context(path),patch('database.get_connection') as db:
                self.assertEqual([item['label'] for item in breadcrumbs()],labels)
                db.assert_not_called()

    def test_spanish_navigation_and_home_target_are_shared(self):
        with app.test_request_context('/evaluations'):
            session['language']='es'
            page=BeautifulSoup(render_template('base.html'),'html.parser')
        self.assertEqual(page.select_one('.app-breadcrumbs a')['href'],'/')
        self.assertIn('Evaluaciones',page.select_one('.app-breadcrumbs').get_text())
        self.assertIn('Configuración',page.select_one('.sidebar-nav').get_text())

    def test_sidebar_controls_are_accessible_without_command_menu(self):
        with app.test_request_context('/'):
            page=BeautifulSoup(render_template('base.html'),'html.parser')
        self.assertIsNone(page.select_one('#commandMenuButton'))
        self.assertEqual(page.select_one('main')['id'],'workspaceContent')
        toggle = page.select_one('#dockToggle')
        self.assertEqual(toggle['aria-controls'], page.select_one('.app-sidebar')['id'])
        self.assertEqual(toggle['aria-expanded'], 'true')
        self.assertIn('Meta+Shift+M', toggle['aria-keyshortcuts'])
        self.assertIsNotNone(toggle.find_parent(class_='sidebar-foot'))
        mobile = page.select_one('#sidebarMobileToggle')
        self.assertEqual(mobile['aria-controls'], 'appSidebar')
        self.assertEqual(mobile['aria-expanded'], 'false')

if __name__=='__main__':unittest.main()
