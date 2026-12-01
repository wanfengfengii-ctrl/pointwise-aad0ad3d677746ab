from floor.action_receipts import CloseReceipt, find_close_receipt, save_close_receipt
from floor.doors import mark_door_closed
from floor.hall_store import HallStore


def execute_online_close(store: HallStore, door_id: str, request_id: str) -> CloseReceipt:
    # Reclaiming an existing receipt is a read and does not consume a write failure.
    with store.read_connection() as db:
        receipt = find_close_receipt(db, request_id)
    if receipt is not None:
        return _match_door(receipt, door_id, store.hall)

    with store.write_transaction() as db:
        # Recheck identity under the write lock before making the only state change.
        receipt = find_close_receipt(db, request_id)
        if receipt is not None:
            return _match_door(receipt, door_id, store.hall)
        mark_door_closed(db, door_id)
        receipt = save_close_receipt(db, request_id, store.hall, door_id)
        if store.before_commit is not None:
            store.before_commit(store.hall)
    return receipt


def _match_door(receipt: CloseReceipt, door_id: str, hall: str) -> CloseReceipt:
    if receipt.door_id != door_id or receipt.hall != hall:
        raise ValueError('request_conflict')
    return receipt
