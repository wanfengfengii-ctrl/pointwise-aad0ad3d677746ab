from dataclasses import dataclass

from operations.confirmation import current_open_doors
from operations.passage_impact import evaluate_passage_impact
from operations.order_store import OrderStore
from routes.route_query import RouteQuery
from visits.card_store import CardStore, VisitCard
from visits.passage import PassageClosure, PassageStore, PassageTerm


class PendingAcceptance(Exception):
    """Raised when a take-down order is accepted pending the visitor's real exit."""

    def __init__(self, payload: dict):
        super().__init__('passage_pending')
        self.payload = payload


@dataclass(frozen=True)
class PassageSettings:
    door_id: str
    exit_policy: object  # 'all' or a single node id (int)


@dataclass(frozen=True)
class PendingOrder:
    closure: PassageClosure


@dataclass(frozen=True)
class OrdinaryOrder:
    hall: str
    door_id: str


def effective_open_doors(directory, passages: PassageStore) -> frozenset[str]:
    # An accepted take-down keeps its door out of every graph until the hall
    # action is confirmed, including the wait after the real exit.
    return current_open_doors(directory) - passages.unconfirmed_passage_doors()


def pending_payload(closure: PassageClosure) -> dict:
    return {'request_id': closure.request_id, 'door_id': closure.door_id,
            'passage_id': closure.passage_request_id,
            'exit_nodes': list(closure.exit_nodes)}


def _edge_by_id(revision, edge_id: str):
    for edge in revision.topology.edges:
        if edge.id == edge_id:
            return edge
    return None


class PassageFlow:
    def __init__(self, settings: PassageSettings, cards: CardStore, passages: PassageStore,
                 orders: OrderStore, routes: RouteQuery, directory):
        self.settings = settings
        self.cards = cards
        self.passages = passages
        self.orders = orders
        self.routes = routes
        self.directory = directory

    # -- helpers -----------------------------------------------------------

    def _open_doors(self) -> frozenset[str]:
        return effective_open_doors(self.directory, self.passages)

    def term_view(self, term: PassageTerm, card: VisitCard) -> dict:
        if term.inside:
            pending = self.passages.pending_closure_for_term(card.id, term.enter_request_id)
            if pending is not None:
                exit_nodes = list(pending.exit_nodes)
            else:
                # Without an accepted take-down the visitor only leaves via the
                # other end of the reported edge (the landing node).
                exit_nodes = [term.to_node]
            resume_node = None
        else:
            exit_nodes = []
            # Exit-based protection runs from the real exit only until the next
            # check-in. Once check-in advances, that resume point is consumed.
            still_on_exited_segment = card.next_index == term.next_index
            if card.finished or card.next_checkpoint is None or not still_on_exited_segment:
                resume_node = None
            else:
                resume_node = term.exit_node
        return {'passage_id': term.enter_request_id,
                'phase': 'inside' if term.inside else 'exited',
                'exit_nodes': exit_nodes,
                'exit_node': term.exit_node,
                'resume_node': resume_node}

    def card_passage_view(self, card: VisitCard) -> dict | None:
        term = self.passages.latest(card.id)
        if term is None:
            return None
        return self.term_view(term, card)

    # -- enter / exit ------------------------------------------------------

    def enter(self, card_id: str, request_id: str, edge_id: str) -> dict:
        card = self.cards.get(card_id)  # unknown_card -> 404
        prior = self.passages.find_by_enter_request(card_id, request_id)
        if prior is not None:
            if prior.inside and prior.edge_id == edge_id:
                return {'passage_id': prior.enter_request_id, 'edge': prior.edge_id,
                        'from': prior.from_node, 'to': prior.to_node}
            raise ValueError('request_conflict')
        if self.passages.request_used(card_id, request_id):
            raise ValueError('request_conflict')
        if card.finished or card.next_checkpoint is None:
            raise ValueError('passage_conflict')

        revision = self.routes.revisions.get(card.revision)
        edge = _edge_by_id(revision, edge_id)
        if edge is None:
            raise ValueError('unknown_edge')
        if edge.source == edge.target or edge.door != self.settings.door_id:
            raise ValueError('passage_conflict')

        # The visitor must still stand at the station the reported edge leaves from.
        start_checkpoint = card.checkpoints[card.next_index - 1]
        graph = self.routes.open_graph(card.revision, self._open_doors())
        start_node = graph.checkpoint_nodes((start_checkpoint,))[0]
        if edge.source != start_node:
            raise ValueError('passage_conflict')

        if edge.door not in self._open_doors():
            raise ValueError('passage_conflict')
        if self.passages.inside_term() is not None:
            raise ValueError('passage_conflict')
        next_node = graph.checkpoint_nodes((card.next_checkpoint,))[0]
        if graph.find_path(edge.target, next_node) is None:
            raise ValueError('passage_conflict')

        term = self.passages.add_term(card, request_id, edge.id, edge.source, edge.target)
        return {'passage_id': term.enter_request_id, 'edge': term.edge_id,
                'from': term.from_node, 'to': term.to_node}

    def exit(self, card_id: str, request_id: str, passage_id: str, exit_node: int) -> dict:
        card = self.cards.get(card_id)  # unknown_card -> 404
        term = self.passages.find_by_enter_request(card_id, passage_id)
        if term is None:
            raise ValueError('unknown_passage')
        if type(exit_node) is not int:
            raise ValueError('unknown_endpoint')

        prior = self.passages.find_by_exit_request(card_id, request_id)
        if prior is not None:
            if prior.enter_request_id == passage_id and prior.exit_node == exit_node:
                return {'passage_id': prior.enter_request_id, 'exit_node': prior.exit_node}
            raise ValueError('request_conflict')
        if self.passages.request_used(card_id, request_id):
            raise ValueError('request_conflict')

        if not term.inside:
            raise ValueError('passage_conflict')
        valid_exits = self.term_view(term, card)['exit_nodes']
        if exit_node not in valid_exits:
            raise ValueError('passage_conflict')

        updated = self.passages.record_exit(term, request_id, exit_node)
        return {'passage_id': updated.enter_request_id, 'exit_node': updated.exit_node}

    # -- take-down ---------------------------------------------------------

    def qualified_exits(self, card: VisitCard, term: PassageTerm,
                        open_doors: frozenset[str]) -> tuple[int, ...]:
        graph = self.routes.open_graph(card.revision, open_doors)
        target = graph.checkpoint_nodes((card.next_checkpoint,))[0]
        candidates = sorted({term.from_node, term.to_node})
        qualified = tuple(node for node in candidates
                          if graph.find_path(node, target) is not None)
        if self.settings.exit_policy == 'all':
            return qualified
        chosen = self.settings.exit_policy
        return (chosen,) if chosen in qualified else ()

    def plan_close(self, door_id: str, request_id: str):
        """Decide how a close request must be handled, without touching the halls."""
        order = self.orders.get(request_id)
        if order is not None and order.door_id != door_id:
            raise ValueError('request_conflict')

        # Replay of the same take-down request: a waiting order returns 202, an
        # order whose visitor already left proceeds to the ordinary hall close.
        unconfirmed = None
        if order is not None:
            unconfirmed = self.passages.unconfirmed_closure_for_door(door_id)
            if unconfirmed is not None and unconfirmed.request_id == request_id:
                waiting = self.passages.pending_closure(request_id)
                if waiting is not None:
                    return PendingOrder(waiting)
                # Real exit recorded: fall through to the ordinary hall close below.
            elif unconfirmed is not None:
                raise ValueError('request_conflict')

        door = self.directory.get(door_id)
        if not door.is_open:
            raise ValueError('door_already_closed')

        # A different request cannot take over an accepted, still unconfirmed order.
        if unconfirmed is None:
            unconfirmed = self.passages.unconfirmed_closure_for_door(door_id)
        if unconfirmed is not None and unconfirmed.request_id != request_id:
            raise ValueError('request_conflict')

        open_doors = current_open_doors(self.directory)
        if door_id == self.settings.door_id:
            inside = self.passages.inside_term()
            if inside is not None:
                card_id, term = inside
                card = self.cards.get(card_id)
                prospective = open_doors - {door_id}
                exits = self.qualified_exits(card, term, prospective)
                if not exits:
                    raise ValueError('unsafe_close')
                # The venue policy (single exit or all qualified exits) is applied
                # through exits_override; at least one published exit must stay viable.
                if not evaluate_passage_impact(
                        self.routes, self.cards, self.passages, open_doors, door_id,
                        preserve_published=False, exits_override=exits):
                    raise ValueError('unsafe_close')
                reserved = self.orders.reserve(request_id, door.hall, door_id)
                closure = PassageClosure(reserved.request_id, door_id, card_id,
                                         term.enter_request_id, exits)
                self.passages.reserve_closure(reserved.request_id, door_id, card_id,
                                              term.enter_request_id, exits)
                return PendingOrder(closure)

        # Other doors and ordinary takes use the passage-aware safety range.
        # The already-accepted take-down keeps its door out of every effective graph.
        effective = effective_open_doors(self.directory, self.passages)
        # preserve_published only while a visitor is still physically inside.
        published = bool(self.passages.pending_passage_doors())
        if not evaluate_passage_impact(
                self.routes, self.cards, self.passages, effective, door_id,
                preserve_published=published):
            raise ValueError('unsafe_close')
        return OrdinaryOrder(door.hall, door_id)
