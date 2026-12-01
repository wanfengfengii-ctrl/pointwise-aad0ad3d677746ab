from dataclasses import dataclass
import sqlite3


@dataclass(frozen=True)
class VisitCard:
    id: str
    revision: str
    checkpoints: tuple[str, ...]
    checkins: tuple[str, ...]
    next_index: int
    finished: bool

    @property
    def next_checkpoint(self) -> str | None:
        if self.next_index == len(self.checkpoints):
            return None
        return self.checkpoints[self.next_index]


class CardStore:
    def __init__(self, db: sqlite3.Connection):
        self.db = db
        db.executescript('''
            CREATE TABLE IF NOT EXISTS cards (
                id INTEGER PRIMARY KEY,
                revision TEXT NOT NULL REFERENCES revisions(id),
                next_index INTEGER NOT NULL DEFAULT 0 CHECK (next_index >= 0),
                finished INTEGER NOT NULL DEFAULT 0 CHECK (finished IN (0, 1))
            );
            CREATE TABLE IF NOT EXISTS card_stops (
                card_id INTEGER NOT NULL REFERENCES cards(id),
                position INTEGER NOT NULL,
                checkpoint TEXT NOT NULL,
                PRIMARY KEY (card_id, position)
            );
            CREATE TABLE IF NOT EXISTS checkins (
                card_id INTEGER NOT NULL,
                position INTEGER NOT NULL,
                checkpoint TEXT NOT NULL,
                PRIMARY KEY (card_id, position),
                FOREIGN KEY (card_id, position) REFERENCES card_stops(card_id, position)
            );
        ''')

    def create(self, revision: str, checkpoints: tuple[str, ...]) -> VisitCard:
        with self.db:
            cursor = self.db.execute('INSERT INTO cards (revision) VALUES (?)', (revision,))
            card_id = cursor.lastrowid
            self.db.executemany('INSERT INTO card_stops VALUES (?, ?, ?)',
                                ((card_id, index, stop) for index, stop in enumerate(checkpoints)))
        return self.get(str(card_id))

    def get(self, card_id: str) -> VisitCard:
        row = self.db.execute('''
            SELECT id, revision, next_index, finished FROM cards
            WHERE id = ? AND CAST(id AS TEXT) = ?
        ''', (card_id, card_id)).fetchone()
        if row is None:
            raise ValueError('unknown_card')
        key, revision, next_index, finished = row
        checkpoints = self.db.execute('''SELECT checkpoint FROM card_stops
            WHERE card_id = ? ORDER BY position''', (key,))
        checkins = self.db.execute('''SELECT checkpoint FROM checkins
            WHERE card_id = ? ORDER BY position''', (key,))
        return VisitCard(str(key), revision, tuple(stop for stop, in checkpoints),
                         tuple(stop for stop, in checkins), next_index, bool(finished))

    def append_checkin(self, card: VisitCard, checkpoint: str) -> VisitCard:
        with self.db:
            cursor = self.db.execute('''
                UPDATE cards SET next_index = next_index + 1
                WHERE id = ? AND next_index = ? AND finished = 0
            ''', (card.id, card.next_index))
            if cursor.rowcount != 1:
                raise ValueError('checkin_out_of_order')
            self.db.execute('INSERT INTO checkins VALUES (?, ?, ?)',
                            (card.id, card.next_index, checkpoint))
        return self.get(card.id)

    def mark_finished(self, card: VisitCard) -> VisitCard:
        with self.db:
            cursor = self.db.execute('''UPDATE cards SET finished = 1
                WHERE id = ? AND next_index = (
                    SELECT COUNT(*) FROM card_stops WHERE card_id = cards.id
                )''', (card.id,))
            if cursor.rowcount != 1:
                raise ValueError('checkpoints_incomplete')
        return self.get(card.id)

    def list_unfinished(self) -> tuple[VisitCard, ...]:
        rows = self.db.execute('SELECT id FROM cards WHERE finished = 0 ORDER BY id')
        return tuple(self.get(str(card_id)) for card_id, in rows)
