from dataclasses import dataclass
import sqlite3


@dataclass(frozen=True)
class CloseReceipt:
    request_id: str
    hall: str
    door_id: str
    action_id: str


def find_close_receipt(db: sqlite3.Connection, request_id: str) -> CloseReceipt | None:
    row = db.execute('''
        SELECT hall, door_id, sequence FROM close_actions WHERE request_id = ?
    ''', (request_id,)).fetchone()
    if row is None:
        return None
    hall, door_id, sequence = row
    return CloseReceipt(request_id, hall, door_id, f'{hall}:{sequence}')


def save_close_receipt(db: sqlite3.Connection, request_id: str, hall: str, door_id: str) -> CloseReceipt:
    cursor = db.execute('''INSERT INTO close_actions (request_id, hall, door_id)
        VALUES (?, ?, ?)''', (request_id, hall, door_id))
    return CloseReceipt(request_id, hall, door_id, f'{hall}:{cursor.lastrowid}')
