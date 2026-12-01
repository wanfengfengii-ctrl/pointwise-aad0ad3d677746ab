from dataclasses import dataclass
import sqlite3

from floor.hall_store import HallStore


@dataclass(frozen=True)
class DoorRecord:
    id: str
    hall: str
    is_open: bool


class DoorDirectory:
    def __init__(self, halls: dict[str, HallStore]):
        self.halls = dict(halls)

    def get(self, door_id: str) -> DoorRecord:
        for door in self.list_doors():
            if door.id == door_id:
                return door
        raise ValueError('unknown_door')

    def list_doors(self) -> tuple[DoorRecord, ...]:
        doors = {}
        for hall, store in sorted(self.halls.items()):
            with store.read_connection() as db:
                for door_id, is_open in db.execute('SELECT id, is_open FROM doors ORDER BY id'):
                    if door_id in doors:
                        raise ValueError('door_hall_conflict')
                    doors[door_id] = DoorRecord(door_id, hall, bool(is_open))
        return tuple(doors.values())

    def register_seed_doors(self, configured: dict[str, str]):
        existing = {door.id: door.hall for door in self.list_doors()}
        missing = {hall: [] for hall in self.halls}
        for door_id, hall in configured.items():
            if hall not in self.halls:
                raise ValueError('invalid_venue_config')
            if door_id in existing:
                if existing[door_id] != hall:
                    raise ValueError('door_hall_conflict')
            else:
                missing[hall].append((door_id,))
        for hall, doors in missing.items():
            if doors:
                with self.halls[hall].write_transaction() as db:
                    db.executemany('INSERT INTO doors (id) VALUES (?)', doors)


def mark_door_closed(db: sqlite3.Connection, door_id: str):
    record = db.execute('SELECT is_open FROM doors WHERE id = ?', (door_id,)).fetchone()
    if record is None:
        raise ValueError('unknown_door')
    if not record[0]:
        raise ValueError('door_already_closed')
    db.execute('UPDATE doors SET is_open = 0 WHERE id = ?', (door_id,))
