from collections import defaultdict
from collections.abc import Iterable

from routes.revisions import RevisionStore, RouteRevision
from routes.shortest_path import PathResult, shortest_path


class OpenRouteGraph:
    def __init__(self, revision: RouteRevision, open_doors: frozenset[str]):
        topology = revision.topology
        self.checkpoints = topology.checkpoints
        self.nodes = frozenset(node.id for node in topology.nodes)
        self.endpoints = {str(node): node for node in self.nodes}
        self.endpoints.update(self.checkpoints)
        self.adjacency = defaultdict(list)
        for edge in topology.edges:
            if edge.door is None or edge.door in open_doors:
                self.adjacency[edge.source].append(edge)

    def endpoint(self, name: str) -> int:
        if name not in self.endpoints:
            raise ValueError('unknown_endpoint')
        return self.endpoints[name]

    def checkpoint_nodes(self, stops: Iterable[str]) -> tuple[int, ...]:
        try:
            return tuple(self.checkpoints[stop] for stop in stops)
        except KeyError as error:
            raise ValueError('unknown_checkpoint') from error

    def find_path(self, start: int, end: int) -> PathResult | None:
        if start not in self.nodes or end not in self.nodes:
            raise ValueError('unknown_endpoint')
        return shortest_path(self.adjacency, start, end)

    def all_pairs_reachable(self, pairs: Iterable[tuple[int, int]]) -> bool:
        return all(self.find_path(start, end) is not None for start, end in pairs)


class RouteQuery:
    def __init__(self, revisions: RevisionStore):
        self.revisions = revisions

    def open_graph(self, revision_id: str, open_doors: frozenset[str]) -> OpenRouteGraph:
        return OpenRouteGraph(self.revisions.get(revision_id), open_doors)

    def preview(self, revision_id: str, start: str, end: str, open_doors: frozenset[str]) -> PathResult:
        graph = self.open_graph(revision_id, open_doors)
        path = graph.find_path(graph.endpoint(start), graph.endpoint(end))
        if path is None:
            raise ValueError('no_route')
        return path
