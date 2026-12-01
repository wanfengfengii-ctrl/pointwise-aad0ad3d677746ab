from dataclasses import dataclass

from routes.route_query import RouteQuery
from visits.commitments import RemainingLegs


@dataclass(frozen=True)
class ClosureImpact:
    card_id: str | None = None
    revision: str | None = None
    leg: tuple[str, str] | None = None

    @property
    def safe(self) -> bool:
        return self.leg is None


def evaluate_closure_impact(routes: RouteQuery, commitments: tuple[RemainingLegs, ...],
                            open_doors: frozenset[str], door_id: str) -> ClosureImpact:
    prospective = open_doors - {door_id}
    graphs = {}
    for commitment in commitments:
        if not commitment.pairs:
            continue
        graph = graphs.get(commitment.revision)
        if graph is None:
            graph = routes.open_graph(commitment.revision, prospective)
            graphs[commitment.revision] = graph
        for leg in commitment.pairs:
            if not graph.all_pairs_reachable((graph.checkpoint_nodes(leg),)):
                return ClosureImpact(commitment.card_id, commitment.revision, leg)
    return ClosureImpact()
