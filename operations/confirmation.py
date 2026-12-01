from floor.action_receipts import CloseReceipt
from floor.door_view import read_door_snapshot
from floor.doors import DoorDirectory
from operations.order_store import LiveOrder, OrderStore


def confirm_online_action(orders: OrderStore, order: LiveOrder, receipt: CloseReceipt | None) -> CloseReceipt:
    if receipt is None:
        raise ValueError('receipt_pending')
    if (receipt.request_id, receipt.hall, receipt.door_id) != (order.request_id, order.hall, order.door_id):
        raise ValueError('receipt_mismatch')
    return orders.record_confirmation(receipt)


def current_open_doors(directory: DoorDirectory) -> frozenset[str]:
    return read_door_snapshot(directory).open_doors
