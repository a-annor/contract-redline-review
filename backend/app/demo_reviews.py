"""Import the recorded example reviews when creating a local database."""
import json
from pathlib import Path

from .store import Store


def seed_demo_reviews(store: Store, path: Path) -> None:
    if not path.is_file():
        return
    reviews = json.loads(path.read_text())
    with store.lock, store.connect() as db:
        for review in reviews:
            run = review['run']
            state = {key: value for key, value in run.items()
                     if key not in {'events', 'archived', 'archived_at'}}
            db.execute('INSERT INTO runs(id,state) VALUES(?,?)', (run['id'], json.dumps(state)))
            for event in review['events']:
                if event['run_id'] != run['id']:
                    raise ValueError('A demo event belongs to a different review.')
                db.execute('INSERT INTO events VALUES(?,?,?,?,?,?,?)', tuple(
                    event[key] for key in ('id', 'run_id', 'at', 'actor_id', 'action', 'detail', 'version')))
            if run.get('archived'):
                db.execute('INSERT INTO run_visibility VALUES(?,?,?)',
                           (run['id'], 1, run['archived_at']))
