"""Worker heartbeat and the interface notice for queued work without a worker."""
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import worker_health
from main import create_app


class WorkerHealthTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.path = Path(self.temporary.name) / 'heartbeat.json'
        environment = patch.dict(os.environ, {'WORKER_HEARTBEAT': str(self.path)})
        environment.start()
        self.addCleanup(environment.stop)
        worker_health._cache.update(at=0.0, value=None)

    def test_a_recent_heartbeat_never_queries_the_database(self):
        worker_health.beat({'acquisitions': 1})
        self.assertEqual(json.loads(self.path.read_text())['active'], {'acquisitions': 1})
        with patch('worker_health.pending_work', side_effect=AssertionError('no query')):
            self.assertIsNone(worker_health.status())

    def test_stale_or_missing_heartbeat_reports_only_waiting_work(self):
        with patch('worker_health.pending_work', return_value={'acquisitions': 0, 'remediations': 0}):
            self.assertIsNone(worker_health.status())
        worker_health._cache.update(at=0.0, value=None)
        self.path.write_text(json.dumps({'at': time.time() - 600}))
        with patch('worker_health.pending_work', return_value={'acquisitions': 2, 'rag_act': 1}):
            waiting = worker_health.status()
        self.assertEqual(waiting['total'], 3)
        with patch('worker_health.pending_work', side_effect=AssertionError('cached')):
            self.assertEqual(worker_health.status()['total'], 3)

    def test_the_notice_names_the_waiting_work_in_spanish(self):
        app = create_app({'TESTING': True, 'HARNESS_ROOT': self.temporary.name})
        app.config['TESTING'] = False
        waiting = {'counts': {'acquisitions': 2, 'remediations': 0, 'rag_act': 1}, 'total': 3, 'last_beat': 0}
        with patch('worker_health.status', return_value=waiting), patch('projects.every', return_value=[]), \
                patch('routes.experiments.get_connection', side_effect=RuntimeError('no database')):
            with app.test_request_context('/'):
                from flask import render_template_string, session
                session['language'] = 'es'
                html = render_template_string('{% extends "base.html" %}{% block content %}{% endblock %}')
        self.assertIn('El worker no está corriendo.', html)
        self.assertIn('3 tareas en cola', html)
        self.assertIn('adquisiciones: 2', html)
        self.assertIn('actualización de RAG-ACT: 1', html)
        self.assertNotIn('remediaciones: 0', html)


if __name__ == '__main__':
    unittest.main()
