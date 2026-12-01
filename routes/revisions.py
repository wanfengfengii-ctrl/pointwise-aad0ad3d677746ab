from dataclasses import dataclass
import json
import sqlite3

from routes.topology import Topology, canonical_topology, valid_name, validate_topology


@dataclass(frozen=True)
class RouteRevision:
    id: str
    topology: Topology


class RevisionStore:
    def __init__(self, db: sqlite3.Connection):
        self.db = db
        with db:
            db.execute('''CREATE TABLE IF NOT EXISTS revisions (
                id TEXT PRIMARY KEY, definition TEXT NOT NULL
            )''')

    def publish(self, revision_id: str, definition: dict, known_doors: frozenset[str]) -> RouteRevision:
        if not valid_name(revision_id):
            raise ValueError('invalid_revision')
        topology = validate_topology(definition, known_doors)
        canonical = json.dumps(canonical_topology(topology), sort_keys=True, separators=(',', ':'))
        with self.db:
            self.db.execute('INSERT INTO revisions VALUES (?, ?) ON CONFLICT(id) DO NOTHING',
                            (revision_id, canonical))
            row = self.db.execute('SELECT definition FROM revisions WHERE id = ?', (revision_id,)).fetchone()
            if row[0] != canonical:
                raise ValueError('revision_conflict')
        return self.get(revision_id)

    def get(self, revision_id: str) -> RouteRevision:
        row = self.db.execute('SELECT definition FROM revisions WHERE id = ?', (revision_id,)).fetchone()
        if row is None:
            raise ValueError('unknown_revision')
        # The door references in a previously committed definition were checked at publication.
        return RouteRevision(revision_id, validate_topology(json.loads(row[0]), None))
