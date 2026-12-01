from dataclasses import dataclass


@dataclass(frozen=True)
class Node:
    id: int


@dataclass(frozen=True)
class Edge:
    id: str
    source: int
    target: int
    metres: int
    door: str | None = None


@dataclass(frozen=True)
class Topology:
    nodes: tuple[Node, ...]
    checkpoints: dict[str, int]
    edges: tuple[Edge, ...]


def valid_name(value):
    return (isinstance(value, str) and bool(value.strip())
            and not any(ord(char) < 32 or 0xD800 <= ord(char) <= 0xDFFF for char in value))


def validate_topology(definition, known_doors: frozenset[str] | None) -> Topology:
    if not isinstance(definition, dict) or set(definition) != {'nodes', 'checkpoints', 'edges'}:
        raise ValueError('invalid_topology')
    nodes = definition['nodes']
    if not isinstance(nodes, list) or not nodes or any(type(node) is not int for node in nodes):
        raise ValueError('invalid_nodes')
    node_ids = set(nodes)
    if len(node_ids) != len(nodes):
        raise ValueError('invalid_nodes')

    checkpoints = definition['checkpoints']
    if not isinstance(checkpoints, dict):
        raise ValueError('invalid_checkpoints')
    for name, node in checkpoints.items():
        if not valid_name(name) or type(node) is not int or node not in node_ids:
            raise ValueError('invalid_checkpoints')

    raw_edges = definition['edges']
    if not isinstance(raw_edges, list):
        raise ValueError('invalid_edge')
    edges = []
    edge_ids = set()
    for item in raw_edges:
        if not isinstance(item, dict) or set(item) - {'id', 'from', 'to', 'metres', 'door'}:
            raise ValueError('invalid_edge')
        edge_id = item.get('id')
        if not valid_name(edge_id) or edge_id in edge_ids:
            raise ValueError('invalid_edge_id')
        source, target = item.get('from'), item.get('to')
        if any(type(node) is not int or node not in node_ids for node in (source, target)):
            raise ValueError('invalid_edge_endpoint')
        metres = item.get('metres')
        if type(metres) is not int or metres <= 0:
            raise ValueError('invalid_metres')
        door = item.get('door')
        if door is not None:
            if not valid_name(door) or (known_doors is not None and door not in known_doors):
                raise ValueError('unknown_door')
        edges.append(Edge(edge_id, source, target, metres, door))
        edge_ids.add(edge_id)
    return Topology(tuple(Node(node) for node in nodes), dict(checkpoints), tuple(edges))


def canonical_topology(topology: Topology) -> dict:
    return {
        'nodes': sorted(node.id for node in topology.nodes),
        'checkpoints': dict(sorted(topology.checkpoints.items())),
        'edges': [
            {'id': edge.id, 'from': edge.source, 'to': edge.target,
             'metres': edge.metres, 'door': edge.door}
            for edge in sorted(topology.edges, key=lambda edge: edge.id)
        ],
    }
