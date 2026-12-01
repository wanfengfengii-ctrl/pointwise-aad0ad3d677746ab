from dataclasses import dataclass
import json
import sqlite3


@dataclass(frozen=True)
class PassageTerm:
    card_id: str
    position: int
    enter_request_id: str
    exit_request_id: str | None
    edge_id: str
    from_node: int
    to_node: int
    exit_node: int | None
    next_index: int

    @property
    def inside(self) -> bool:
        return self.exit_node is None


@dataclass(frozen=True)
class PassageClosure:
    request_id: str
    door_id: str
    card_id: str
    passage_request_id: str
    exit_nodes: tuple[int, ...]


class PassageStore:
    def __init__(self, db: sqlite3.Connection):
        self.db = db
        db.executescript('''
            CREATE TABLE IF NOT EXISTS passage_terms (
                card_id INTEGER NOT NULL REFERENCES cards(id),
                position INTEGER NOT NULL,
                enter_request_id TEXT NOT NULL,
                exit_request_id TEXT,
                edge_id TEXT NOT NULL,
                from_node INTEGER NOT NULL,
                to_node INTEGER NOT NULL,
                exit_node INTEGER,
                next_index INTEGER NOT NULL,
                PRIMARY KEY (card_id, position),
                UNIQUE (card_id, enter_request_id)
            );
            CREATE TABLE IF NOT EXISTS passage_closures (
                request_id TEXT PRIMARY KEY,
                door_id TEXT NOT NULL,
                card_id INTEGER NOT NULL,
                passage_request_id TEXT NOT NULL,
                exit_nodes TEXT NOT NULL
            );
        ''')

    def terms(self, card_id: str) -> tuple[PassageTerm, ...]:
        rows = self.db.execute('''
            SELECT card_id, position, enter_request_id, exit_request_id, edge_id,
                   from_node, to_node, exit_node, next_index
            FROM passage_terms WHERE card_id = ? ORDER BY position
        ''', (card_id,)).fetchall()
        return tuple(PassageTerm(*row) for row in rows)

    def latest(self, card_id: str) -> PassageTerm | None:
        terms = self.terms(card_id)
        return terms[-1] if terms else None

    def find_by_enter_request(self, card_id: str, request_id: str) -> PassageTerm | None:
        row = self.db.execute('''
            SELECT card_id, position, enter_request_id, exit_request_id, edge_id,
                   from_node, to_node, exit_node, next_index
            FROM passage_terms WHERE card_id = ? AND enter_request_id = ?
        ''', (card_id, request_id)).fetchone()
        return None if row is None else PassageTerm(*row)

    def find_by_exit_request(self, card_id: str, request_id: str) -> PassageTerm | None:
        row = self.db.execute('''
            SELECT card_id, position, enter_request_id, exit_request_id, edge_id,
                   from_node, to_node, exit_node, next_index
            FROM passage_terms WHERE card_id = ? AND exit_request_id = ?
        ''', (card_id, request_id)).fetchone()
        return None if row is None else PassageTerm(*row)

    def request_used(self, card_id: str, request_id: str) -> bool:
        row = self.db.execute('''
            SELECT 1 FROM passage_terms
            WHERE card_id = ? AND (enter_request_id = ? OR exit_request_id = ?)
        ''', (card_id, request_id, request_id)).fetchone()
        return row is not None

    def inside_term(self) -> tuple[str, PassageTerm] | None:
        row = self.db.execute('''
            SELECT card_id, position, enter_request_id, exit_request_id, edge_id,
                   from_node, to_node, exit_node, next_index
            FROM passage_terms WHERE exit_node IS NULL
            ORDER BY card_id, position LIMIT 1
        ''').fetchone()
        if row is None:
            return None
        return str(row[0]), PassageTerm(*row)

    def add_term(self, card: 'VisitCard', request_id: str, edge_id: str,
                 from_node: int, to_node: int) -> PassageTerm:
        with self.db:
            position = self.db.execute(
                'SELECT COUNT(*) FROM passage_terms WHERE card_id = ?', (card.id,)).fetchone()[0]
            self.db.execute('''
                INSERT INTO passage_terms
                    (card_id, position, enter_request_id, edge_id, from_node, to_node, next_index)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            ''', (card.id, position, request_id, edge_id, from_node, to_node, card.next_index))
        return self.find_by_enter_request(card.id, request_id)

    def record_exit(self, term: PassageTerm, request_id: str, exit_node: int) -> PassageTerm:
        with self.db:
            cursor = self.db.execute('''
                UPDATE passage_terms SET exit_request_id = ?, exit_node = ?
                WHERE card_id = ? AND position = ? AND exit_node IS NULL
            ''', (request_id, exit_node, term.card_id, term.position))
            if cursor.rowcount != 1:
                raise ValueError('passage_conflict')
        return self.find_by_enter_request(term.card_id, term.enter_request_id)

    def reserve_closure(self, request_id: str, door_id: str, card_id: str,
                        passage_request_id: str, exit_nodes: tuple[int, ...]) -> None:
        with self.db:
            self.db.execute('''
                INSERT INTO passage_closures
                    (request_id, door_id, card_id, passage_request_id, exit_nodes)
                VALUES (?, ?, ?, ?, ?)
            ''', (request_id, door_id, int(card_id), passage_request_id,
                  json.dumps(list(exit_nodes), separators=(',', ':'))))

    def pending_closure(self, request_id: str) -> PassageClosure | None:
        row = self.db.execute('''
            SELECT pc.request_id, pc.door_id, pc.card_id, pc.passage_request_id, pc.exit_nodes
            FROM passage_closures pc
            JOIN live_orders lo ON lo.request_id = pc.request_id
            JOIN passage_terms pt ON pt.card_id = pc.card_id
                AND pt.enter_request_id = pc.passage_request_id
            WHERE pc.request_id = ? AND lo.action_id IS NULL AND pt.exit_node IS NULL
        ''', (request_id,)).fetchone()
        if row is None:
            return None
        return PassageClosure(row[0], row[1], str(row[2]), row[3], tuple(json.loads(row[4])))

    def pending_closure_for_door(self, door_id: str) -> PassageClosure | None:
        row = self.db.execute('''
            SELECT pc.request_id, pc.door_id, pc.card_id, pc.passage_request_id, pc.exit_nodes
            FROM passage_closures pc
            JOIN live_orders lo ON lo.request_id = pc.request_id
            JOIN passage_terms pt ON pt.card_id = pc.card_id
                AND pt.enter_request_id = pc.passage_request_id
            WHERE pc.door_id = ? AND lo.action_id IS NULL AND pt.exit_node IS NULL
            LIMIT 1
        ''', (door_id,)).fetchone()
        if row is None:
            return None
        return PassageClosure(row[0], row[1], str(row[2]), row[3], tuple(json.loads(row[4])))

    def unconfirmed_closure_for_door(self, door_id: str) -> PassageClosure | None:
        """Any accepted take-down whose hall action is not confirmed yet.

        Holds even after the real exit, so the door stays out of every effective
        graph until the hall actually closes it.
        """
        row = self.db.execute('''
            SELECT pc.request_id, pc.door_id, pc.card_id, pc.passage_request_id, pc.exit_nodes
            FROM passage_closures pc
            JOIN live_orders lo ON lo.request_id = pc.request_id
            WHERE pc.door_id = ? AND lo.action_id IS NULL
            LIMIT 1
        ''', (door_id,)).fetchone()
        if row is None:
            return None
        return PassageClosure(row[0], row[1], str(row[2]), row[3], tuple(json.loads(row[4])))

    def pending_closure_for_term(self, card_id: str, enter_request_id: str) -> PassageClosure | None:
        row = self.db.execute('''
            SELECT pc.request_id, pc.door_id, pc.card_id, pc.passage_request_id, pc.exit_nodes
            FROM passage_closures pc
            JOIN live_orders lo ON lo.request_id = pc.request_id
            JOIN passage_terms pt ON pt.card_id = pc.card_id
                AND pt.enter_request_id = pc.passage_request_id
            WHERE pc.card_id = ? AND pc.passage_request_id = ?
                AND lo.action_id IS NULL AND pt.exit_node IS NULL
        ''', (card_id, enter_request_id)).fetchone()
        if row is None:
            return None
        return PassageClosure(row[0], row[1], str(row[2]), row[3], tuple(json.loads(row[4])))

    def unconfirmed_passage_doors(self) -> frozenset[str]:
        """Doors with an accepted but unconfirmed take-down (held post-exit too)."""
        rows = self.db.execute('''
            SELECT DISTINCT pc.door_id FROM passage_closures pc
            JOIN live_orders lo ON lo.request_id = pc.request_id
            WHERE lo.action_id IS NULL
        ''').fetchall()
        return frozenset(door_id for door_id, in rows)

    def pending_passage_doors(self) -> frozenset[str]:
        """Doors whose take-down still has a visitor physically inside."""
        rows = self.db.execute('''
            SELECT DISTINCT pc.door_id FROM passage_closures pc
            JOIN live_orders lo ON lo.request_id = pc.request_id
            JOIN passage_terms pt ON pt.card_id = pc.card_id
                AND pt.enter_request_id = pc.passage_request_id
            WHERE lo.action_id IS NULL AND pt.exit_node IS NULL
        ''').fetchall()
        return frozenset(door_id for door_id, in rows)
