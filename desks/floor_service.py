from dataclasses import asdict

from floor.action_receipts import find_close_receipt
from floor.live_close import execute_online_close
from operations.confirmation import confirm_online_action
from operations.live_orders import execute_close_order, submit_online_close
from operations.order_query import lookup_online_order
from operations.passage_flow import (
    OrdinaryOrder,
    PendingAcceptance,
    PendingOrder,
    PassageFlow,
    pending_payload,
)


class FloorService:
    def __init__(self, directory, routes, cards, orders, passages=None, passage_settings=None):
        self.directory = directory
        self.routes = routes
        self.cards = cards
        self.orders = orders
        self.passages = passages
        self.passage_flow = None
        if passages is not None and passage_settings is not None:
            self.passage_flow = PassageFlow(
                passage_settings, cards, passages, orders, routes, directory)
        self.send_close = self.execute_at_hall
        self.fetch_receipt = self.read_hall_receipt

    def submit_close(self, door_id, request_id):
        if self.passage_flow is None:
            receipt = submit_online_close(self.orders, self.directory, self.routes, self.cards,
                                          door_id, request_id, self.send_close, self.fetch_receipt)
            return asdict(receipt)

        # A previous attempt may already have reached the hall and only lost its reply.
        order = self.orders.get(request_id)
        if order is not None and order.receipt is None:
            receipt = self.fetch_receipt(order.hall, request_id)
            if receipt is not None:
                return asdict(confirm_online_action(self.orders, order, receipt))

        plan = self.passage_flow.plan_close(door_id, request_id)
        if isinstance(plan, PendingOrder):
            raise PendingAcceptance(pending_payload(plan.closure))

        # OrdinaryOrder: run the standard hall transaction under the original request id.
        if isinstance(plan, OrdinaryOrder):
            receipt = execute_close_order(self.orders, self.directory, door_id, request_id,
                                          self.send_close, self.fetch_receipt)
            return asdict(receipt)

        raise RuntimeError('unreachable close plan')  # pragma: no cover

    def lookup_order(self, request_id):
        if self.passage_flow is not None:
            pending = self.passages.pending_closure(request_id)
            if pending is not None:
                raise PendingAcceptance(pending_payload(pending))
        return asdict(lookup_online_order(self.orders, request_id))

    def execute_at_hall(self, hall, door_id, request_id):
        store = self._hall(hall)
        return execute_online_close(store, door_id, request_id)

    def read_hall_receipt(self, hall, request_id):
        store = self._hall(hall)
        with store.read_connection() as db:
            receipt = find_close_receipt(db, request_id)
        return receipt

    def _hall(self, hall):
        if hall not in self.directory.halls:
            raise ValueError('unknown_hall')
        return self.directory.halls[hall]
