"""Worker heartbeat: the interface warns when queued work has no running worker.

The worker writes a small file on the shared /data mount on every loop. The web
reads it and, only when it is stale, counts pending work (database and RAG-ACT
job file). The answer is cached briefly so pages do not query on every request.
"""
import json
import os
import time
from pathlib import Path

STALE_SECONDS = 120
CACHE_SECONDS = 10
_cache = {'at': 0.0, 'value': None}


def heartbeat_path():
    return Path(os.getenv('WORKER_HEARTBEAT', '/data/worker-heartbeat.json'))


def beat(active=None):
    """Called by the worker loop; never raises (a full disk must not stop work)."""
    path = heartbeat_path()
    try:
        temporary = path.with_name(path.name + '.tmp')
        temporary.write_text(json.dumps({'at': time.time(), 'pid': os.getpid(), 'active': active or {}}))
        temporary.replace(path)
    except OSError:
        pass


def last_beat():
    try:
        return float(json.loads(heartbeat_path().read_text()).get('at') or 0)
    except (OSError, ValueError, TypeError, AttributeError):
        return 0.0


def pending_work():
    from database import get_connection
    counts = {}
    conn = get_connection()
    cursor = conn.cursor()
    try:
        for name, sql in (
                ('acquisitions', "SELECT COUNT(*) FROM experiments WHERE status IN ('queued','running')"),
                ('remediations', "SELECT COUNT(*) FROM remediation_runs WHERE status IN ('queued','running')"),
                ('categorization', "SELECT COUNT(*) FROM url_category_jobs WHERE id=1 AND status IN ('queued','running','stopping')")):
            cursor.execute(sql)
            counts[name] = int(cursor.fetchone()[0] or 0)
    finally:
        cursor.close()
        conn.close()
    try:
        import rag_corpus
        counts['rag_act'] = int(rag_corpus.read_json('job.json').get('status') in ('queued', 'running'))
    except Exception:
        counts['rag_act'] = 0
    return counts


def status(now=None):
    """None while the worker is alive or nothing waits; otherwise the waiting work."""
    now = time.time() if now is None else now
    if now - last_beat() <= STALE_SECONDS:
        return None
    if now - _cache['at'] < CACHE_SECONDS:
        return _cache['value']
    try:
        counts = pending_work()
    except Exception:
        counts = {}
    value = {'counts': counts, 'total': sum(counts.values()), 'last_beat': last_beat()} if sum(counts.values()) else None
    _cache.update(at=now, value=value)
    return value
