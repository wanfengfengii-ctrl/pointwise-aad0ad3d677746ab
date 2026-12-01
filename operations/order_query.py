from floor.action_receipts import CloseReceipt
from operations.order_store import OrderStore


def lookup_online_order(orders: OrderStore, request_id: str) -> CloseReceipt:
    order = orders.get(request_id)
    if order is None:
        raise ValueError('unknown_order')
    if order.receipt is None:
        raise ValueError('order_pending')
    return order.receipt
