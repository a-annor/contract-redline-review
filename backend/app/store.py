"""Small SQLite repository: versioned run documents and append-only action events."""
import json
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def run_record(row):
    record = json.loads(row['state'])
    record['archived'] = bool(row['archived'])
    record['archived_at'] = row['changed_at'] if record['archived'] else None
    if row['changed_at'] and row['changed_at'] > record.get('updated_at', ''):
        # Visibility changes are separate from terms, but are still newer UI
        # snapshots. A late poll must not undo an archive or restore on screen.
        record['updated_at'] = row['changed_at']
    return record


class Store:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.lock = threading.RLock()
        with self.connect() as db:
            db.execute('CREATE TABLE IF NOT EXISTS runs (id TEXT PRIMARY KEY, state TEXT NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS events (id TEXT PRIMARY KEY, run_id TEXT NOT NULL, at TEXT NOT NULL, actor_id TEXT NOT NULL, action TEXT NOT NULL, detail TEXT NOT NULL, version INTEGER NOT NULL)')
            db.execute('CREATE INDEX IF NOT EXISTS events_run ON events(run_id, at)')
            db.execute('CREATE TABLE IF NOT EXISTS run_visibility (run_id TEXT PRIMARY KEY, archived INTEGER NOT NULL, changed_at TEXT NOT NULL)')

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        """Commit or roll back an operation, then release its connection."""
        db = sqlite3.connect(self.path, timeout=15)
        db.row_factory = sqlite3.Row
        try:
            # SQLite's context manager handles transactions but does not close the connection.
            with db:
                yield db
        finally:
            db.close()

    def create_run(self, title, matter, actor_id='counsel-demo', current_date='2026-11-04', *, run_id=None):
        record = {
            'id': run_id or uuid4().hex, 'title': title, 'matter': matter,
            'actor_id': actor_id, 'current_date': current_date, 'version': 1,
            'created_at': now(), 'updated_at': now(), 'status': 'queued', 'stage': 'Queued',
            'error': None, 'amendments': [], 'evidence': [], 'documents': [], 'issues': [],
            'clauses': [], 'viewed_evidence_ids': [], 'summary': {'text': '', 'evidence_ids': [], 'edited': False, 'stale': False},
            'cover_note_assessment': '', 'cover_note_citations': [], 'cover_note_findings': [], 'facts': [],
            'escalations': [], 'reviewed': False, 'model_runs': [],
            'archived': False, 'archived_at': None,
        }
        self.save(record)
        self.event(record, actor_id, 'run_created', 'Review started')
        return record

    def save(self, record, *, preserve_views=False, audit_events=()):
        # Visibility is separate so an in-flight worker cannot undo an archive
        # by saving the older run snapshot it began processing.
        with self.lock, self.connect() as db:
            if preserve_views:
                # Processing holds a source snapshot while counsel can open
                # documents. Its later saves must retain those newer openings.
                previous = db.execute('SELECT state FROM runs WHERE id=?', (record['id'],)).fetchone()
                if previous:
                    latest = json.loads(previous['state'])
                    for key in ('viewed_evidence_ids', 'role_evidence_views', 'document_open_versions'):
                        if key in latest:
                            record[key] = latest[key]
            record['updated_at'] = now()
            state = {k: v for k, v in record.items() if k not in {'events', 'archived', 'archived_at'}}
            db.execute('INSERT INTO runs(id,state) VALUES(?,?) ON CONFLICT(id) DO UPDATE SET state=excluded.state', (record['id'], json.dumps(state)))
            for audit in audit_events:
                self._insert_event(db, record, *audit)

    def get(self, run_id):
        with self.connect() as db:
            row = db.execute('SELECT r.state, v.archived, v.changed_at FROM runs r LEFT JOIN run_visibility v ON v.run_id=r.id WHERE r.id=?', (run_id,)).fetchone()
        if not row:
            raise KeyError(run_id)
        return run_record(row)

    def list(self):
        with self.connect() as db:
            rows = db.execute('SELECT r.state, v.archived, v.changed_at FROM runs r LEFT JOIN run_visibility v ON v.run_id=r.id ORDER BY r.rowid DESC').fetchall()
        return [run_record(row) for row in rows]

    def set_archived(self, run_id, archived):
        with self.lock:
            self.get(run_id)  # Reject visibility records for nonexistent runs.
            with self.connect() as db:
                db.execute('INSERT INTO run_visibility(run_id,archived,changed_at) VALUES(?,?,?) ON CONFLICT(run_id) DO UPDATE SET archived=excluded.archived, changed_at=excluded.changed_at',
                           (run_id, int(archived), now()))

    def event(self, run, actor_id, action, detail):
        with self.lock, self.connect() as db:
            self._insert_event(db, run, actor_id, action, detail)

    @staticmethod
    def _insert_event(db, run, actor_id, action, detail):
        db.execute('INSERT INTO events VALUES(?,?,?,?,?,?,?)', (uuid4().hex, run['id'], now(), actor_id, action, detail, run['version']))

    def events(self, run_id):
        with self.connect() as db:
            return [dict(r) for r in db.execute('SELECT * FROM events WHERE run_id=? ORDER BY at,rowid', (run_id,))]

    def recover_interrupted(self):
        for run in self.list():
            if run['status'] in {'queued', 'extracting', 'assessing', 'validating', 'summarizing'}:
                run.update(status='failed', stage='Interrupted', error='Processing was interrupted. Retry to resume using cached evidence.')
                self.save(run)
                self.event(run, 'system', 'run_interrupted', 'Retry available')
