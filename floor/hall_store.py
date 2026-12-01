from contextlib import contextmanager
from pathlib import Path
import sqlite3


class HallStore:
    def __init__(self, hall: str, path: Path, before_commit=None):
        self.hall = hall
        self.path = path
        self.before_commit = before_commit

    def initialize(self):
        with self.write_transaction() as db:
            db.execute('''CREATE TABLE IF NOT EXISTS doors (
                id TEXT PRIMARY KEY,
                is_open INTEGER NOT NULL DEFAULT 1 CHECK (is_open IN (0, 1))
            )''')
            db.execute('''CREATE TABLE IF NOT EXISTS close_actions (
                sequence INTEGER PRIMARY KEY,
                request_id TEXT NOT NULL UNIQUE,
                hall TEXT NOT NULL,
                door_id TEXT NOT NULL UNIQUE REFERENCES doors(id)
            )''')

    @contextmanager
    def read_connection(self):
        db = sqlite3.connect(self.path)
        try:
            db.execute('PRAGMA foreign_keys = ON')
            yield db
        finally:
            db.close()

    @contextmanager
    def write_transaction(self, *, live_action=False):
        with self.read_connection() as db:
            with db:
                db.execute('BEGIN IMMEDIATE')
                yield db
                if live_action and self.before_commit is not None:
                    self.before_commit(self.hall)
