from dataclasses import asdict
import json
import unittest

from tests.support import VenueCase, sample


class WorkdayTests(VenueCase):
    def test_http_workday(self):
        layout = sample('morning.json')
        stops = ['P', 'Q', 'T']
        self.assertEqual(self.ok(self.publish(layout)), {'revision': 'morning'})
        invalid = {**layout, 'revision': 'bad-map', 'edges': [{**layout['edges'][0], 'to': 99}]}
        self.assertEqual(self.publish(invalid), (400, {'error': 'invalid_edge_endpoint'}))
        opening = self.ok(self.preview('morning', 'P', 'T'))
        self.assertEqual(opening, {'edges': ['a', 'b', 'e'], 'metres': 7})
        issued = self.ok(self.issue('morning', stops))
        card = issued['id']
        self.assertEqual(issued, {'id': card, 'revision': 'morning', 'checkpoints': stops})
        self.assertEqual(self.ok(self.check_in(card, 'P'))['next_checkpoint'], 'Q')

        receipt = self.ok(self.close_door('E', 'take-down-east'))
        expected_receipt = {'request_id': 'take-down-east', 'hall': 'east', 'door_id': 'E', 'action_id': 'east:1'}
        expected = {'route': {'edges': ['c', 'd', 'e'], 'metres': 9},
                    'actual_doors': {'E': False, 'W': True}, 'receipt': expected_receipt}
        actual = {'route': self.ok(self.preview('morning', 'P', 'T')),
                  'actual_doors': self.actual_doors(), 'receipt': receipt}
        self.assertEqual(actual, expected)
        self.assertEqual(asdict(self.actual_receipt('east', 'take-down-east')), receipt)
        self.assertEqual(self.close_door('W', 'keep-detour'), (409, {'error': 'unsafe_close'}))
        self.assertEqual(self.ok(self.check_in(card, 'Q'))['next_checkpoint'], 'T')
        self.assertEqual(self.ok(self.check_in(card, 'T'))['next_checkpoint'], None)
        finished = self.ok(self.finish(card))
        self.reopen()
        downstream_expected = {
            'card': {'id': card, 'revision': 'morning', 'checkpoints': ['P', 'Q', 'T'],
                     'checkins': ['P', 'Q', 'T'], 'next_checkpoint': None, 'finished': True},
            'order': expected_receipt,
        }
        downstream_actual = {'card': self.ok(self.read_card(card)),
                             'order': self.ok(self.lookup('take-down-east'))}
        self.assertEqual(finished, downstream_expected['card'])
        self.assertEqual(downstream_actual, downstream_expected)
        self.assertEqual(self.actual_doors(), expected['actual_doors'])
        print('POINTWISE_SCENARIO ' + json.dumps({
            'case_id': 'v6',
            'input': {'config': self.config, 'revision': layout, 'checkpoints': stops,
                      'close': {'door_id': 'E', 'request_id': 'take-down-east'}},
            'expected': expected, 'actual': actual,
            'downstream_expected': downstream_expected, 'downstream_actual': downstream_actual,
            'code_paths': ['routes/route_query.py', 'routes/shortest_path.py', 'visits/commitments.py',
                           'operations/impact.py', 'floor/live_close.py', 'operations/confirmation.py',
                           'visits/card_store.py'],
            'oracle': '开馆东路 2+2+3 米，关 E 后只剩西路 3+3+3 米。首笔动作属于东厅。按 P、Q、T 三次签到后原单和原卡应可重开复核。',
        }, ensure_ascii=False, sort_keys=True), flush=True)


if __name__ == '__main__':
    unittest.main(verbosity=2)
