from itertools import pairwise

from routes.route_query import RouteQuery
from routes.topology import valid_name
from visits.card_store import CardStore, VisitCard


def issue_card(cards: CardStore, routes: RouteQuery, revision: str,
               checkpoints: list[str], open_doors: frozenset[str]) -> VisitCard:
    if not isinstance(checkpoints, list) or not checkpoints:
        raise ValueError('invalid_checkpoints')
    if any(not valid_name(checkpoint) for checkpoint in checkpoints):
        raise ValueError('invalid_checkpoints')
    graph = routes.open_graph(revision, open_doors)
    nodes = graph.checkpoint_nodes(checkpoints)
    if not graph.all_pairs_reachable(pairwise(nodes)):
        raise ValueError('unreachable_card')
    return cards.create(revision, tuple(checkpoints))
