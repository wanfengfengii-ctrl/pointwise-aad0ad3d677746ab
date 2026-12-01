from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from heapq import heappop, heappush

from routes.topology import Edge


@dataclass(frozen=True)
class PathResult:
    metres: int
    edges: tuple[str, ...]


def shortest_path(adjacency: Mapping[int, Sequence[Edge]], start: int, end: int) -> PathResult | None:
    best = {start: (0, ())}
    queue = [(0, (), start)]
    while queue:
        metres, edge_ids, node = heappop(queue)
        if best[node] != (metres, edge_ids):
            continue
        if node == end:
            return PathResult(metres, edge_ids)
        for edge in adjacency.get(node, ()):
            candidate = (metres + edge.metres, edge_ids + (edge.id,))
            previous = best.get(edge.target)
            # Positive edge lengths rule out a strict prefix among equal-distance
            # paths to this vertex. Extending either path preserves their order.
            if previous is None or candidate < previous:
                best[edge.target] = candidate
                heappush(queue, (*candidate, edge.target))
    return None
