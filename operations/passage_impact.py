from dataclasses import dataclass
from itertools import pairwise

from routes.route_query import RouteQuery
from visits.commitments import RemainingLegs, remaining_legs
from visits.passage import PassageStore, PassageTerm
from visits.card_store import CardStore, VisitCard


@dataclass(frozen=True)
class ProtectedSegment:
    card_id: str
    revision: str
    start_node: int
    end_checkpoint: str
    exit_nodes: tuple[int, ...]


def _current_segment(store: PassageStore, card: VisitCard, term: PassageTerm,
                     exits_override: tuple[int, ...] | None = None) -> ProtectedSegment | None:
    """Node-based protection of the current leg for a card on its latest term.

    While inside, the candidate starts are the published (or ordinary) exits.
    After a real exit and before the next check-in, the only start is the actual
    exit node the walk resumes from.
    """
    if card.finished or card.next_index >= len(card.checkpoints):
        return None
    next_stop = card.checkpoints[card.next_index]
    if term.inside:
        # Published exits are fixed while a take-down order waits for the real exit.
        pending = store.pending_closure_for_term(card.id, term.enter_request_id)
        if pending is not None:
            exits = pending.exit_nodes
        elif exits_override is not None:
            exits = exits_override
        else:
            # Without an accepted take-down the only ordinary exit is the other end.
            exits = (term.to_node,)
        start_node = term.from_node
    else:
        exits = (term.exit_node,)
        start_node = term.exit_node
    return ProtectedSegment(card.id, card.revision, start_node, next_stop, exits)


def protected_commitments(cards: CardStore, passages: PassageStore,
                          exits_override: tuple[int, ...] | None = None):
    """Return normal legs plus the node-based current segment of the active card.

    A card on an inside term, or on an exited term before its next check-in, gets
    a node-based protected segment for the current leg; later legs still follow
    the card's original stop order. All other cards keep checkpoint-based legs.
    """
    legs: list[RemainingLegs] = []
    segments: list[ProtectedSegment] = []
    for card in cards.list_unfinished():
        term = passages.latest(card.id)
        # An exited term protects node-based only until the next check-in advances.
        on_active_term = term is not None and (
            term.inside
            or (term.exit_node is not None and card.next_index == term.next_index))
        if on_active_term:
            segment = _current_segment(passages, card, term, exits_override)
            if segment is not None:
                segments.append(segment)
                # The current leg is replaced by the node-based protected segment;
                # later legs still follow the card's original stop order.
                later_pairs = tuple(pairwise(card.checkpoints[card.next_index:]))
                if later_pairs:
                    legs.append(RemainingLegs(card.id, card.revision, later_pairs))
        else:
            remaining = remaining_legs(card)
            if remaining.pairs:
                legs.append(remaining)
    return tuple(legs), tuple(segments)


def _leg_blocked(graph, leg) -> bool:
    return not graph.all_pairs_reachable((graph.checkpoint_nodes(leg),))


def evaluate_passage_impact(routes: RouteQuery, cards: CardStore, passages: PassageStore,
                            open_doors: frozenset[str], closing_door: str,
                            *, preserve_published: bool,
                            exits_override: tuple[int, ...] | None = None) -> bool:
    """Whether closing ``closing_door`` keeps every in-transit commitment feasible.

    ``preserve_published`` must hold after a take-down order was already accepted:
    every published exit of the inside card has to stay viable. During the first
    assessment at least one qualified exit is enough. ``exits_override`` carries the
    venue's single-exit policy for the first assessment of the passage door.
    """
    prospective = open_doors - {closing_door}
    legs, segments = protected_commitments(cards, passages, exits_override)
    graphs = {}

    def graph_for(revision):
        graph = graphs.get(revision)
        if graph is None:
            graph = routes.open_graph(revision, prospective)
            graphs[revision] = graph
        return graph

    for leg in legs:
        graph = graph_for(leg.revision)
        if any(_leg_blocked(graph, pair) for pair in leg.pairs):
            return False

    for segment in segments:
        graph = graph_for(segment.revision)
        target = graph.checkpoint_nodes((segment.end_checkpoint,))[0]
        viable = [node for node in segment.exit_nodes
                  if graph.find_path(node, target) is not None]
        if not viable:
            return False
        if preserve_published and len(viable) != len(segment.exit_nodes):
            return False
    return True
