from dataclasses import asdict

from floor.action_receipts import find_close_receipt
from floor.live_close import execute_online_close
from operations.live_orders import submit_online_close
from operations.order_query import lookup_online_order


class FloorService:
    def __init__(self, directory, routes, cards, orders):
        self.directory = directory
        self.routes = routes
        self.cards = cards
        self.orders = orders
        self.send_close = self.execute_at_hall
        self.fetch_receipt = self.read_hall_receipt

    def submit_close(self, door_id, request_id):
        receipt = submit_online_close(self.orders, self.directory, self.routes, self.cards,
                                      door_id, request_id, self.send_close, self.fetch_receipt)
        return asdict(receipt)

    def lookup_order(self, request_id):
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
