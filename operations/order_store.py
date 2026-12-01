from dataclasses import dataclass
import sqlite3

from floor.action_receipts import CloseReceipt


@dataclass(frozen=True)
class LiveOrder:
    request_id: str
    hall: str
    door_id: str
    receipt: CloseReceipt | None = None


class OrderStore:
    def __init__(self, db: sqlite3.Connection, before_confirmation=None):
        self.db = db
        self.before_confirmation = before_confirmation
        with db:
            db.execute('''CREATE TABLE IF NOT EXISTS live_orders (
                request_id TEXT PRIMARY KEY,
                hall TEXT NOT NULL,
                door_id TEXT NOT NULL,
                action_id TEXT UNIQUE
            )''')

    def get(self, request_id: str) -> LiveOrder | None:
        row = self.db.execute('''SELECT hall, door_id, action_id FROM live_orders
            WHERE request_id = ?''', (request_id,)).fetchone()
        if row is None:
            return None
        hall, door_id, action_id = row
        receipt = None if action_id is None else CloseReceipt(request_id, hall, door_id, action_id)
        return LiveOrder(request_id, hall, door_id, receipt)

    def reserve(self, request_id: str, hall: str, door_id: str) -> LiveOrder:
        with self.db:
            self.db.execute('''INSERT INTO live_orders (request_id, hall, door_id)
                VALUES (?, ?, ?) ON CONFLICT(request_id) DO NOTHING''', (request_id, hall, door_id))
            order = self.get(request_id)
            if (order.hall, order.door_id) != (hall, door_id):
                raise ValueError('request_conflict')
        return order

    def record_confirmation(self, receipt: CloseReceipt) -> CloseReceipt:
        with self.db:
            cursor = self.db.execute('''UPDATE live_orders SET action_id = ?
                WHERE request_id = ? AND hall = ? AND door_id = ? AND action_id IS NULL''',
                (receipt.action_id, receipt.request_id, receipt.hall, receipt.door_id))
            if cursor.rowcount == 1:
                if self.before_confirmation is not None:
                    self.before_confirmation(receipt)
            else:
                order = self.get(receipt.request_id)
                if order is None or order.receipt != receipt:
                    raise ValueError('receipt_mismatch')
        return receipt

    def confirmed_door_actions(self) -> dict[str, str]:
        return dict(self.db.execute('''SELECT door_id, action_id FROM live_orders
            WHERE action_id IS NOT NULL ORDER BY door_id'''))
