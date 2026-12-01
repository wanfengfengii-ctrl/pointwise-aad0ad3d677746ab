from tests.support import VenueCase, revision


class VisitTests(VenueCase):
    def setUp(self):
        super().setUp()
        graph = revision('gallery', {'C': 0, 'A': 1, 'B': 2}, [
            ('ca', 0, 1, 2, None), ('ab', 1, 2, 3, None),
        ])
        self.ok(self.publish(graph))

    def test_issue_checkin_finish_reopen(self):
        issued = self.ok(self.issue('gallery', ['C', 'A', 'B']))
        card = issued['id']
        self.assertEqual(issued, {'id': card, 'revision': 'gallery', 'checkpoints': ['C', 'A', 'B']})
        for stop, next_stop in [('C', 'A'), ('A', 'B'), ('B', None)]:
            self.assertEqual(self.ok(self.check_in(card, stop)),
                             {'id': card, 'reached': stop, 'next_checkpoint': next_stop})
        expected = {**issued, 'checkins': ['C', 'A', 'B'], 'next_checkpoint': None, 'finished': True}
        self.assertEqual(self.ok(self.finish(card)), expected)
        self.reopen()
        self.assertEqual(self.ok(self.read_card(card)), expected)
        self.assertEqual(self.ok(self.finish(card)), expected)
        self.assertEqual(self.check_in(card, 'B'), (409, {'error': 'card_finished'}))

    def test_single_stop_requires_checkin(self):
        card = self.ok(self.issue('gallery', ['B']))['id']
        self.assertEqual(self.finish(card), (409, {'error': 'checkpoints_incomplete'}))
        self.assertEqual(self.ok(self.check_in(card, 'B'))['next_checkpoint'], None)
        finished = self.ok(self.finish(card))
        self.assertTrue(finished['finished'])
        self.assertEqual(finished['checkins'], ['B'])

    def test_finish_guard_and_unknown_card(self):
        card = self.ok(self.issue('gallery', ['C', 'A', 'B']))['id']
        self.ok(self.check_in(card, 'C'))
        before = self.read_card(card)
        self.assertEqual(self.finish(card), (409, {'error': 'checkpoints_incomplete'}))
        self.assertEqual(self.read_card(card), before)
        self.assertEqual(self.finish('999'), (404, {'error': 'unknown_card'}))
        self.assertEqual(self.check_in('999', 'A'), (404, {'error': 'unknown_card'}))

    def test_reject_unreachable_card(self):
        self.assertEqual(self.issue('gallery', ['B', 'C']), (409, {'error': 'unreachable_card'}))
        self.assertEqual(self.read_card('1'), (404, {'error': 'unknown_card'}))
        self.assertEqual(self.card_count(), 0)

    def test_reject_unreachable_later_leg(self):
        graph = revision('fork', {'P': 0, 'Q': 1, 'T': 2}, [
            ('pq', 0, 1, 2, None), ('pt', 0, 2, 2, None),
        ])
        self.ok(self.publish(graph))
        card = self.ok(self.issue('fork', ['P', 'T']))['id']
        before = self.read_card(card)
        self.assertEqual(self.issue('fork', ['P', 'Q', 'T']), (409, {'error': 'unreachable_card'}))
        self.assertEqual(self.card_count(), 1)
        self.assertEqual(self.read_card(card), before)
        self.assertEqual(self.issue('fork', ['P', 'missing']), (400, {'error': 'unknown_checkpoint'}))
        self.assertEqual(self.issue('fork', []), (400, {'error': 'invalid_checkpoints'}))

    def test_out_of_order_checkin(self):
        card = self.ok(self.issue('gallery', ['C', 'A', 'B']))['id']
        before = self.ok(self.read_card(card))
        self.assertEqual(self.check_in(card, 'B'), (409, {'error': 'checkin_out_of_order'}))
        self.assertEqual(self.ok(self.read_card(card)), before)
        self.assertEqual(before['checkins'], [])
        self.assertEqual(before['next_checkpoint'], 'C')
        self.assertEqual(self.ok(self.check_in(card, 'C'))['next_checkpoint'], 'A')

    def test_repeated_checkpoint_is_a_distinct_position(self):
        card = self.ok(self.issue('gallery', ['C', 'C', 'A']))['id']
        self.assertEqual(self.ok(self.check_in(card, 'C'))['next_checkpoint'], 'C')
        self.assertEqual(self.ok(self.check_in(card, 'C'))['next_checkpoint'], 'A')
        self.ok(self.check_in(card, 'A'))
        self.assertEqual(self.ok(self.finish(card))['checkins'], ['C', 'C', 'A'])
