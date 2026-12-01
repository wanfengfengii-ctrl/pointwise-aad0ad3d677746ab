from collections.abc import Callable

from floor.action_receipts import CloseReceipt
from floor.doors import DoorDirectory
from operations.confirmation import confirm_online_action, current_open_doors
from operations.impact import evaluate_closure_impact
from operations.order_store import OrderStore
from routes.route_query import RouteQuery
from visits.card_store import CardStore
from visits.commitments import active_commitments


def execute_close_order(orders: OrderStore, directory: DoorDirectory, door_id: str,
                        request_id: str,
                        send_close: Callable[[str, str, str], CloseReceipt | None],
                        read_receipt: Callable[[str, str], CloseReceipt | None]) -> CloseReceipt:
    """Reserve and confirm a close order whose impact was already accepted."""
    order = orders.get(request_id)
    if order is not None:
        if order.door_id != door_id:
            raise ValueError('request_conflict')
        if order.receipt is not None:
            return order.receipt
        receipt = read_receipt(order.hall, request_id)
        if receipt is not None:
            return confirm_online_action(orders, order, receipt)

    door = directory.get(door_id)
    if not door.is_open:
        raise ValueError('door_already_closed')
    if order is None:
        order = orders.reserve(request_id, door.hall, door_id)
    receipt = send_close(door.hall, door_id, request_id)
    return confirm_online_action(orders, order, receipt)


def submit_online_close(orders: OrderStore, directory: DoorDirectory, routes: RouteQuery,
                        cards: CardStore, door_id: str, request_id: str,
                        send_close: Callable[[str, str, str], CloseReceipt | None],
                        read_receipt: Callable[[str, str], CloseReceipt | None]) -> CloseReceipt:
    order = orders.get(request_id)
    if order is not None:
        if order.door_id != door_id:
            raise ValueError('request_conflict')
        if order.receipt is not None:
            return order.receipt
        receipt = read_receipt(order.hall, request_id)
        if receipt is not None:
            return confirm_online_action(orders, order, receipt)

    door = directory.get(door_id)
    if not door.is_open:
        raise ValueError('door_already_closed')
    impact = evaluate_closure_impact(routes, active_commitments(cards),
                                     current_open_doors(directory), door_id)
    if not impact.safe:
        raise ValueError('unsafe_close')
    order = orders.reserve(request_id, door.hall, door_id)
    receipt = send_close(door.hall, door_id, request_id)
    return confirm_online_action(orders, order, receipt)
