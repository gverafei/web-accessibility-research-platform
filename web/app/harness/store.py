"""Process-safe private catalogue; immutable evidence and explicit mutable checkpoints."""
import json
import fcntl
import os
import sqlite3
import time
import uuid
from contextlib import closing, contextmanager
from pathlib import Path

from .contracts import SCHEMA, canonical, digest, utf8


class Conflict(ValueError):
    pass


class Store:
    def __init__(self, root=None):
        self.root = Path(root or os.getenv('HARNESS_ROOT', '/data/harness'))
        self.read_only = os.getenv('HARNESS_READ_ONLY') == '1'
        self.path = self.root / 'catalogue.sqlite3'
        if self.read_only:
            if not self.path.is_file():
                raise FileNotFoundError(self.path)
            return
        self.root.mkdir(parents=True, exist_ok=True)
        # Concurrent workers shared one rollback-journal
        # database and a reader could block a writer ("database is locked").
        # The journal policy stays the storage administrator's: a deployment
        # may request one through HARNESS_STORE_JOURNAL (WAL is recommended,
        # which lets readers and the single writer proceed concurrently).
        journal = os.getenv('HARNESS_STORE_JOURNAL', '').strip().upper()
        if journal in ('WAL', 'DELETE'):
            with closing(sqlite3.connect(self.path, timeout=60)) as db:
                db.execute('PRAGMA journal_mode=' + journal)
        with self.connect() as db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS records (
                    id TEXT PRIMARY KEY, kind TEXT NOT NULL, campaign TEXT NOT NULL,
                    payload TEXT NOT NULL, hash TEXT NOT NULL, created REAL NOT NULL);
                CREATE INDEX IF NOT EXISTS record_scope ON records(kind,campaign,created);
                CREATE INDEX IF NOT EXISTS taxonomy_supplement_lookup
                    ON records(json_extract(payload,'$.supplement_fingerprint'),created,id)
                    WHERE kind='taxonomy_assessment';
                CREATE INDEX IF NOT EXISTS capture_screenshot_lookup
                    ON records(json_extract(payload,'$.screenshot_path')) WHERE kind='capture';
                CREATE INDEX IF NOT EXISTS verification_case_source_lookup
                    ON records(json_extract(payload,'$.source_id')) WHERE kind='verification_case';
                CREATE TABLE IF NOT EXISTS checkpoints (
                    id TEXT PRIMARY KEY, revision INTEGER NOT NULL, payload TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS claims (id TEXT PRIMARY KEY, owner TEXT NOT NULL, expires REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS partitions (
                    study TEXT NOT NULL, domain TEXT NOT NULL, partition TEXT NOT NULL,
                    PRIMARY KEY(study,domain));
            ''')
        os.chmod(self.path, 0o600)

    @contextmanager
    def connect(self):
        if self.read_only:
            from urllib.parse import quote
            db = sqlite3.connect('file:' + quote(str(self.path)) + '?mode=ro', uri=True, timeout=30)
        else:
            db = sqlite3.connect(self.path, timeout=120)
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        db.execute('PRAGMA busy_timeout=120000')
        try:
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def append(self, kind, payload, campaign='', ident=None):
        ident = ident or uuid.uuid4().hex
        data = {'schema': SCHEMA, **payload}
        with self.connect() as db:
            db.execute('INSERT INTO records VALUES (?,?,?,?,?,?) ON CONFLICT(id) DO NOTHING',
                       (ident, kind, campaign, canonical(data), digest(data), time.time()))
            record = self.unpack(db.execute('SELECT * FROM records WHERE id=?', (ident,)).fetchone())
            if record['kind'] != kind or record['hash'] != digest(data):
                raise Conflict('Evidence identifier already names different content: ' + ident)
        return record

    @contextmanager
    def named_lock(self, ident):
        directory = self.root / 'evidence-locks'
        directory.mkdir(exist_ok=True)
        with (directory / (digest(ident) + '.lock')).open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(lock, fcntl.LOCK_UN)

    @contextmanager
    def capacity(self, ident, slots):
        """Hold one of ``slots`` places shared by every thread and process."""
        directory = self.root / 'evidence-locks'
        directory.mkdir(exist_ok=True)
        handles = [(directory / (digest(ident + '-' + str(index)) + '.lock')).open('a') for index in range(slots)]
        held = None
        try:
            while held is None:
                for handle in handles:
                    try:
                        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        held = handle
                        break
                    except BlockingIOError:
                        continue
                else:
                    time.sleep(.05)
            yield
        finally:
            for handle in handles:
                handle.close()  # Closing releases the lock.

    def get(self, ident):
        with self.connect() as db:
            row = db.execute('SELECT * FROM records WHERE id=?', (ident,)).fetchone()
        if row is None:
            raise KeyError(ident)
        return self.unpack(row)

    @staticmethod
    def unpack(row):
        data = json.loads(row['payload'])
        if digest(data) != row['hash']:
            raise Conflict('Evidence checksum mismatch')
        return {'id': row['id'], 'kind': row['kind'], 'campaign': row['campaign'],
                'created': row['created'], 'hash': row['hash'], 'data': data}

    def list(self, kind=None, campaign=None):
        clauses, args = [], []
        for key, value in (('kind', kind), ('campaign', campaign)):
            if value is not None:
                clauses.append(key + '=?'); args.append(value)
        query = 'SELECT * FROM records' + (' WHERE ' + ' AND '.join(clauses) if clauses else '') + ' ORDER BY created,id'
        with self.connect() as db:
            rows = db.execute(query, args).fetchall()
        return [self.unpack(row) for row in rows]

    def checkpoint(self, ident, value=None, revision=None):
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT revision,payload FROM checkpoints WHERE id=?', (ident,)).fetchone()
            if value is None:
                return (json.loads(row['payload']), row['revision']) if row else ({}, 0)
            current = row['revision'] if row else 0
            if revision is not None and revision != current:
                raise Conflict('Checkpoint changed; reload before updating')
            db.execute('INSERT INTO checkpoints VALUES (?,?,?) ON CONFLICT(id) DO UPDATE SET revision=excluded.revision,payload=excluded.payload',
                       (ident, current + 1, canonical(value)))
            return value, current + 1

    def claim(self, ident, owner, seconds=900):
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT * FROM claims WHERE id=?', (ident,)).fetchone()
            if row and row['expires'] > time.time() and row['owner'] != owner:
                return False
            db.execute('INSERT INTO claims VALUES (?,?,?) ON CONFLICT(id) DO UPDATE SET owner=excluded.owner,expires=excluded.expires',
                       (ident, owner, time.time() + seconds))
        return True

    def release(self, ident, owner):
        with self.connect() as db:
            db.execute('DELETE FROM claims WHERE id=? AND owner=?', (ident, owner))

    def assign_domain(self, study, domain, partition):
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT partition FROM partitions WHERE study=? AND domain=?', (study, domain)).fetchone()
            if row and row['partition'] != partition:
                raise Conflict('Domain already belongs to a different study partition: ' + domain)
            db.execute('INSERT OR IGNORE INTO partitions VALUES (?,?,?)', (study, domain, partition))

    def blob(self, content, role, campaign='', media_type='text/plain', shareable=False):
        import hashlib
        raw = utf8(content) if isinstance(content, str) else content
        sha = hashlib.sha256(raw).hexdigest()
        directory = self.root / 'blobs'; directory.mkdir(exist_ok=True)
        path = directory / sha
        if not path.exists():
            temporary = directory / (sha + '.' + uuid.uuid4().hex)
            with temporary.open('xb') as stream:
                stream.write(raw); stream.flush(); os.fsync(stream.fileno())
            os.chmod(temporary, 0o600); os.replace(temporary, path)
        return self.append('artifact', {'sha256': sha, 'size': len(raw), 'role': role,
                                       'media_type': media_type, 'shareable': bool(shareable)}, campaign)

    def read_blob(self, ident):
        import hashlib
        record = self.get(ident)
        if record['kind'] != 'artifact':
            raise ValueError('Not an artifact')
        data = (self.root / 'blobs' / record['data']['sha256']).read_bytes()
        if hashlib.sha256(data).hexdigest() != record['data']['sha256']:
            raise Conflict('Artifact checksum mismatch')
        return data

    # Deleting a remediation run removed its SQL rows and files but
    # left its harness campaign behind (records, ledger calls, checkpoints, blobs). Besides
    # wasting space, a reused run id would find stale decisions recorded under its keys.
    def purge_run(self, run_ident, dry_run=False):
        return self.purge_runs([run_ident], dry_run=dry_run)

    def purge_runs(self, run_idents, dry_run=False):
        """Remove deleted runs' campaigns in one pass, keeping records other campaigns cite."""
        import re
        summary = {'runs': 0, 'records': 0, 'calls': 0, 'kept_referenced': 0, 'blobs': 0}
        with self.connect() as db:
            campaigns, ids = {}, set()
            for run_ident in run_idents:
                head = db.execute('SELECT campaign FROM records WHERE id=?', (run_ident,)).fetchone()
                if not head:
                    continue
                campaign = head['campaign']
                if db.execute("SELECT count(*) FROM records WHERE campaign=? AND id LIKE 'sql-run-%' "
                              "AND id<>? AND id NOT LIKE ?", (campaign, run_ident, run_ident + '-%')).fetchone()[0]:
                    raise Conflict('Campaign is shared with another run; nothing was purged')
                campaigns[campaign] = run_ident
                ids |= {row['id'] for row in db.execute(
                    'SELECT id FROM records WHERE campaign=? OR id=? OR id LIKE ?',
                    (campaign, run_ident, run_ident + '-%'))}
            if not campaigns:
                return summary
            marks = ','.join('?' * len(campaigns))
            cited = set()
            token = re.compile(r'[0-9A-Za-z][0-9A-Za-z_.:-]{15,}')
            for row in db.execute('SELECT payload FROM records WHERE campaign NOT IN (%s)' % marks, list(campaigns)):
                cited.update(match for match in token.findall(row['payload']) if match in ids)
            removable = sorted(ids - cited)
            has_calls = bool(db.execute("SELECT 1 FROM sqlite_master WHERE name='calls'").fetchone())
            summary.update(runs=len(campaigns), records=len(removable), kept_referenced=len(ids & cited),
                           calls=db.execute('SELECT count(*) FROM calls WHERE campaign IN (%s)' % marks,
                                            list(campaigns)).fetchone()[0] if has_calls else 0)
        if dry_run:
            return summary
        # One transaction per part: deleting 29 runs at once held the write lock for minutes and
        # the worker failed with "database is locked".
        for start in range(0, len(removable), 200):
            part = removable[start:start + 200]
            with self.connect() as db:
                db.execute('DELETE FROM records WHERE id IN (%s)' % ','.join('?' * len(part)), part)
        with self.connect() as db:
            if has_calls:
                db.execute('DELETE FROM calls WHERE campaign IN (%s)' % marks, list(campaigns))
            for run_ident in campaigns.values():
                db.execute('DELETE FROM checkpoints WHERE id=? OR id LIKE ?', (run_ident, run_ident + '-%'))
                db.execute('DELETE FROM claims WHERE id=? OR id LIKE ?', (run_ident, run_ident + '-%'))
            live = {json.loads(row['payload'])['sha256'] for row in db.execute(
                "SELECT payload FROM records WHERE kind='artifact'")}
        directory = self.root / 'blobs'
        if directory.is_dir():
            for path in directory.iterdir():
                # A blob is written before its artifact record; spare recent files of live runs.
                if (path.is_file() and '.' not in path.name and path.name not in live
                        and time.time() - path.stat().st_mtime > 3600):
                    path.unlink(missing_ok=True)
                    summary['blobs'] += 1
        return summary
