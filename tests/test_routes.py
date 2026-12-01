from copy import deepcopy

from tests.support import VenueCase, revision, sample


class RouteTests(VenueCase):
    def tied_revision(self):
        return revision('equal', {'P': 0, 'T': 3}, [
            ('a', 0, 1, 2, 'E'), ('z', 1, 3, 2, None),
            ('b', 0, 2, 1, 'W'), ('c', 2, 3, 3, None),
        ])

    def test_publish_and_tie_break(self):
        self.assertEqual(self.ok(self.publish(self.tied_revision())), {'revision': 'equal'})
        route = self.ok(self.preview('equal', 'P', 'T'))
        self.assertEqual(route, {'edges': ['a', 'z'], 'metres': 4})
        self.assertIs(type(route['metres']), int)

    def test_full_sequence_with_reordered_edges(self):
        normal = self.tied_revision()
        reversed_graph = deepcopy(normal)
        reversed_graph['revision'] = 'reversed'
        reversed_graph['nodes'].reverse()
        reversed_graph['edges'].reverse()
        for graph in (normal, reversed_graph):
            self.ok(self.publish(graph))
        self.reopen()
        for name in ('equal', 'reversed'):
            self.assertEqual(self.ok(self.preview(name, 'P', 'T')), {'edges': ['a', 'z'], 'metres': 4})

    def test_endpoint_results_and_large_metres(self):
        distance = 10**25
        graph = revision('long', {'P': 0, 'Q': 1, 'T': 2}, [
            ('a', 0, 1, distance, None), ('b', 1, 2, 7, None),
        ])
        self.ok(self.publish(graph))
        self.reopen()
        self.assertEqual(self.ok(self.preview('long', 'P', '0')), {'edges': [], 'metres': 0})
        self.assertEqual(self.ok(self.preview('long', 'P', 'T')), {'edges': ['a', 'b'], 'metres': distance + 7})
        self.assertEqual(self.preview('long', 'T', 'P'), (404, {'error': 'no_route'}))
        self.assertEqual(self.preview('long', 'missing', 'T'), (404, {'error': 'unknown_endpoint'}))
        self.assertEqual(self.preview('missing', 'P', 'T'), (404, {'error': 'unknown_revision'}))

    def test_unknown_door_preserves_revision(self):
        graph = sample('morning.json')
        self.ok(self.publish(graph))
        before = self.preview('morning', 'P', 'T')
        graph['revision'] = 'bad-door'
        graph['edges'][0]['door'] = 'G'
        self.assertEqual(self.publish(graph), (404, {'error': 'unknown_door'}))
        self.assertEqual(self.preview('bad-door', 'P', 'T'), (404, {'error': 'unknown_revision'}))
        self.assertEqual(self.preview('morning', 'P', 'T'), before)

    def test_dangling_endpoint_and_invalid_checkpoint(self):
        graph = self.tied_revision()
        self.ok(self.publish(graph))
        for field, code in [('edge', 'invalid_edge_endpoint'), ('checkpoint', 'invalid_checkpoints')]:
            with self.subTest(field=field):
                invalid = deepcopy(graph)
                invalid['revision'] = field
                if field == 'edge':
                    invalid['edges'][0]['to'] = 99
                else:
                    invalid['checkpoints']['T'] = 99
                self.assertEqual(self.publish(invalid), (400, {'error': code}))
                self.assertEqual(self.preview(field, 'P', 'T'), (404, {'error': 'unknown_revision'}))
        self.assertEqual(self.ok(self.preview('equal', 'P', 'T')), {'edges': ['a', 'z'], 'metres': 4})

    def test_revision_conflict_and_canonical_replay(self):
        graph = self.tied_revision()
        first = self.publish(graph)
        graph['edges'].reverse()
        graph['nodes'].reverse()
        self.assertEqual(self.publish(graph), first)
        graph['edges'][0]['metres'] = 1
        self.assertEqual(self.publish(graph), (409, {'error': 'revision_conflict'}))
        self.assertEqual(self.ok(self.preview('equal', 'P', 'T')), {'edges': ['a', 'z'], 'metres': 4})

    def test_invalid_metres(self):
        for metres in (0, -3, 1.5, '2', True, False):
            with self.subTest(metres=metres):
                graph = revision('bad-metres', {'P': 0, 'T': 1}, [('a', 0, 1, metres, None)])
                self.assertEqual(self.publish(graph), (400, {'error': 'invalid_metres'}))
                self.assertEqual(self.preview('bad-metres', 'P', 'T'), (404, {'error': 'unknown_revision'}))

    def test_duplicate_identifiers_and_json_members(self):
        graph = self.tied_revision()
        graph['nodes'].append(graph['nodes'][0])
        self.assertEqual(self.publish(graph), (400, {'error': 'invalid_nodes'}))
        graph['nodes'].pop()
        graph['edges'][1]['id'] = graph['edges'][0]['id']
        self.assertEqual(self.publish(graph), (400, {'error': 'invalid_edge_id'}))
        from http.client import HTTPConnection
        connection = HTTPConnection('127.0.0.1', self.server.server_port, timeout=5)
        try:
            connection.request('POST', '/revisions', b'{"revision":"x","revision":"y"}')
            response = connection.getresponse()
            self.assertEqual(response.status, 400)
            self.assertEqual(response.read(), b'{"error": "invalid_json"}')
        finally:
            connection.close()
