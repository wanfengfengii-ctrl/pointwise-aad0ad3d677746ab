from dataclasses import asdict

from copy import deepcopy

from tests.passage_support import PassageCase
from tests.support import sample


class AllExitsPassageTests(PassageCase):
    exit_policy = 'all'

    def test_enter_exit_replay_and_card_view(self):
        card = self.prepared_card('return-only')
        view = self.ok(self.read_card(card))
        self.assertEqual(view['passage'], {
            'passage_id': 'enter-1', 'phase': 'inside',
            'exit_nodes': [1], 'exit_node': None, 'resume_node': None})
        # Same request id and parameters replay the frozen first result.
        self.assertEqual(self.ok(self.enter(card, 'enter-1')),
                         {'passage_id': 'enter-1', 'edge': 'entry', 'from': 0, 'to': 1})
        # Check-in is forbidden while inside.
        self.assertEqual(self.check_in(card, 'T'),
                         (409, {'error': 'checkin_out_of_order'}))
        # Only the entry-station side keeps a route after E is removed.
        self.assertEqual(self.close_door('E', 'close-east'),
                         (202, {'request_id': 'close-east', 'door_id': 'E',
                                'passage_id': 'enter-1', 'exit_nodes': [0]}))
        self.assertEqual(self.lookup('close-east'),
                         (202, {'request_id': 'close-east', 'door_id': 'E',
                                'passage_id': 'enter-1', 'exit_nodes': [0]}))
        # Published exits are frozen while waiting for the real exit.
        view = self.ok(self.read_card(card))
        self.assertEqual(view['passage']['exit_nodes'], [0])
        # The hall door stays physically open while the order is pending.
        self.assertEqual(self.actual_doors(), {'E': True, 'W': True})
        # The door is treated as stopped for previews crossing it and new cards.
        # walk has no door, so P->T still works in return-only.
        self.assertEqual(self.ok(self.preview('return-only', 'P', 'T')),
                         {'edges': ['walk'], 'metres': 2})
        self.assertEqual(self.enter(card, 'enter-2'),
                         (409, {'error': 'passage_conflict'}))
        # Only the published exit is accepted.
        self.assertEqual(self.leave(card, 'exit-1', 'enter-1', 1),
                         (409, {'error': 'passage_conflict'}))
        self.assertEqual(self.ok(self.leave(card, 'exit-1', 'enter-1', 0)),
                         {'passage_id': 'enter-1', 'exit_node': 0})
        self.assertEqual(self.ok(self.leave(card, 'exit-1', 'enter-1', 0)),
                         {'passage_id': 'enter-1', 'exit_node': 0})
        view = self.ok(self.read_card(card))
        self.assertEqual(view['passage'], {
            'passage_id': 'enter-1', 'phase': 'exited',
            'exit_nodes': [], 'exit_node': 0, 'resume_node': 0})
        # Re-investing the original request id now performs the real take-down.
        receipt = self.ok(self.close_door('E', 'close-east'))
        self.assertEqual(receipt, {'request_id': 'close-east', 'hall': 'east',
                                   'door_id': 'E', 'action_id': 'east:1'})
        self.assertEqual(self.ok(self.lookup('close-east')), receipt)
        self.assertEqual(self.actual_doors(), {'E': False, 'W': True})
        # The original check-ins are retained and the walk resumes from the real exit.
        self.assertEqual(self.ok(self.check_in(card, 'T'))['next_checkpoint'], None)
        finished = self.ok(self.finish(card))
        self.assertTrue(finished['finished'])
        self.assertEqual(finished['checkins'], ['P', 'T'])
        self.assertEqual(finished['passage']['resume_node'], None)

    def test_return_only_publishes_entry_side(self):
        card = self.prepared_card('return-only')
        status, payload = self.close_door('E', 'take')
        self.assertEqual(status, 202, payload)
        self.assertEqual(payload['exit_nodes'], [0])

    def test_forward_only_publishes_landing_side(self):
        card = self.prepared_card('forward-only')
        status, payload = self.close_door('E', 'take')
        self.assertEqual(status, 202, payload)
        self.assertEqual(payload['exit_nodes'], [1])
        self.assertEqual(self.ok(self.leave(card, 'exit-1', 'enter-1', 1))['exit_node'], 1)
        self.assertEqual(self.ok(self.read_card(card))['passage']['resume_node'], 1)

    def test_both_publishes_every_qualified_exit(self):
        card = self.prepared_card('both')
        status, payload = self.close_door('E', 'take')
        self.assertEqual(status, 202, payload)
        self.assertEqual(payload['exit_nodes'], [0, 1])

    def test_both_w_close_blocked_when_landing_is_published(self):
        card = self.prepared_card('both')
        self.assertEqual(self.close_door('E', 'take')[1]['exit_nodes'], [0, 1])
        # L's continuation crosses W; closing W would strand that published exit.
        self.assertEqual(self.close_door('W', 'west-take'),
                         (409, {'error': 'unsafe_close'}))
        self.assertEqual(self.actual_doors(), {'E': True, 'W': True})
        self.assertEqual(self.lookup('west-take'), (404, {'error': 'unknown_order'}))

    def test_reopen_preserves_pending_order(self):
        card = self.prepared_card('both')
        pending = self.close_door('E', 'take')[1]
        before = self.read_card(card)
        self.reopen(self.config)
        self.assertEqual(self.close_door('E', 'take'), (202, pending))
        self.assertEqual(self.read_card(card), before)
        self.assertEqual(self.actual_doors(), {'E': True, 'W': True})

    def test_unknown_references_and_bad_requests(self):
        card = self.prepared_card('return-only')
        self.assertEqual(self.request('POST', '/cards/999/passage',
                                      {'action': 'enter', 'request_id': 'x', 'edge': 'entry'}),
                         (404, {'error': 'unknown_card'}))
        self.assertEqual(self.enter(card, 'enter-x', 'missing'),
                         (404, {'error': 'unknown_edge'}))
        self.assertEqual(self.leave(card, 'exit-x', 'missing-term', 0),
                         (404, {'error': 'unknown_passage'}))
        self.assertEqual(self.enter(card, 'enter-1', 'return'),
                         (409, {'error': 'request_conflict'}))
        self.assertEqual(self.request('POST', f'/cards/{card}/passage',
                                      {'action': 'wander', 'request_id': 'x'}),
                         (400, {'error': 'invalid_body'}))
        self.assertEqual(self.request('POST', f'/cards/{card}/passage',
                                      {'action': 'exit', 'request_id': 'x',
                                       'passage_id': 'enter-1', 'exit_node': 'nope'}),
                         (400, {'error': 'invalid_body'}))

    def test_edge_must_cross_passage_door(self):
        self.ok(self.publish_named('both'))
        card = self.ok(self.issue('both', ['P', 'T']))['id']
        self.ok(self.check_in(card, 'P'))
        # walk has no door at all.
        self.assertEqual(self.enter(card, 'enter-x', 'walk'),
                         (409, {'error': 'passage_conflict'}))

    def test_enter_requires_next_stop_and_reachable_landing(self):
        self.ok(self.publish_named('return-only'))
        single = self.ok(self.issue('return-only', ['P']))['id']
        self.ok(self.check_in(single, 'P'))
        self.assertEqual(self.enter(single, 'enter-x'),
                         (409, {'error': 'passage_conflict'}))
        # A card that never checked in cannot enter.
        fresh = self.ok(self.issue('return-only', ['P', 'T']))['id']
        self.assertEqual(self.enter(fresh, 'enter-x'),
                         (409, {'error': 'passage_conflict'}))

    def test_no_second_card_inside(self):
        first = self.prepared_card('both')
        other = self.ok(self.issue('both', ['P', 'T']))['id']
        self.ok(self.check_in(other, 'P'))
        self.assertEqual(self.enter(other, 'enter-other'),
                         (409, {'error': 'passage_conflict'}))
        self.ok(self.leave(first, 'exit-1', 'enter-1', 1))
        self.ok(self.check_in(first, 'T'))
        # After the passage emptied, the next card can enter.
        self.assertEqual(self.ok(self.enter(other, 'enter-other'))['passage_id'],
                         'enter-other')

    def test_different_request_cannot_take_over_pending_door(self):
        card = self.prepared_card('return-only')
        first = self.close_door('E', 'take')
        self.assertEqual(first, (202, first[1]))
        self.assertEqual(self.close_door('E', 'intruder'),
                         (409, {'error': 'request_conflict'}))

    def test_normal_exit_rejects_unpublished_node(self):
        card = self.prepared_card('both')
        # Without a take-down, the entry-station side is not a valid exit.
        self.assertEqual(self.leave(card, 'exit-1', 'enter-1', 0),
                         (409, {'error': 'passage_conflict'}))
        self.assertEqual(self.ok(self.leave(card, 'exit-1', 'enter-1', 1))['exit_node'], 1)


class PostExitPreservationTests(PassageCase):
    exit_policy = 'all'

    def test_w_blocked_after_landing_exit_but_open_after_entry_exit(self):
        # Published both exits while waiting: closing W would strand the L exit.
        card = self.prepared_card('both')
        self.assertEqual(self.close_door('E', 'take')[1]['exit_nodes'], [0, 1])
        self.assertEqual(self.close_door('W', 'west-take'),
                         (409, {'error': 'unsafe_close'}))
        # Exit at the entry side P: the real remaining route is walk, which avoids W.
        self.ok(self.leave(card, 'exit-1', 'enter-1', 0))
        receipt = self.ok(self.close_door('W', 'west-take'))
        self.assertEqual(receipt['door_id'], 'W')
        self.assertEqual(self.actual_doors(), {'E': True, 'W': False})

    def test_w_still_blocked_after_landing_exit(self):
        card = self.prepared_card('both')
        self.assertEqual(self.close_door('E', 'take')[1]['exit_nodes'], [0, 1])
        # Exit at the landing side L: the real continuation crosses W.
        self.ok(self.leave(card, 'exit-1', 'enter-1', 1))
        self.assertEqual(self.close_door('W', 'west-take'),
                         (409, {'error': 'unsafe_close'}))
        self.assertEqual(self.actual_doors(), {'E': True, 'W': True})
        # The original take-down can still complete once the route is feasible.
        self.assertEqual(self.ok(self.close_door('E', 'take'))['door_id'], 'E')


class SingleExitPolicyTests(PassageCase):
    exit_policy = 0

    def test_policy_publishes_only_designated_qualified_exit(self):
        card = self.prepared_card('both')
        status, payload = self.close_door('E', 'take')
        self.assertEqual(status, 202, payload)
        self.assertEqual(payload['exit_nodes'], [0])
        self.assertEqual(self.leave(card, 'exit-1', 'enter-1', 1),
                         (409, {'error': 'passage_conflict'}))
        self.assertEqual(self.ok(self.leave(card, 'exit-1', 'enter-1', 0))['exit_node'], 0)

    def test_designated_exit_unqualified_rejects_closure(self):
        # In forward-only, node 0 cannot continue to T: the single policy loses.
        card = self.prepared_card('forward-only')
        self.assertEqual(self.close_door('E', 'take'),
                         (409, {'error': 'unsafe_close'}))
        self.assertEqual(self.actual_doors(), {'E': True, 'W': True})
        self.assertEqual(self.lookup('take'), (404, {'error': 'unknown_order'}))

    def test_w_closure_safe_when_only_entry_side_published(self):
        card = self.prepared_card('both')
        self.assertEqual(self.close_door('E', 'take')[1]['exit_nodes'], [0])
        # W is irrelevant to the P-side continuation that was published.
        receipt = self.ok(self.close_door('W', 'west-take'))
        self.assertEqual(receipt['door_id'], 'W')
        self.assertEqual(self.actual_doors(), {'E': True, 'W': False})


class ReentryAfterExitTests(PassageCase):
    exit_policy = 'all'

    def test_second_term_after_checkin(self):
        self.ok(self.publish_named('both'))
        # Build a three-stop card so a second leg exists after the first exit.
        definition = next(item for item in sample('passage.json')['revisions']
                         if item['revision'] == 'both')
        graph = deepcopy(definition)
        graph['revision'] = 'twice'
        graph['checkpoints'] = {'P': 0, 'L': 1, 'T': 2}
        self.ok(self.request('POST', '/revisions', graph))
        card = self.ok(self.issue('twice', ['P', 'L', 'T']))['id']
        self.ok(self.check_in(card, 'P'))
        self.assertEqual(self.ok(self.enter(card, 'in-1'))['from'], 0)
        self.assertEqual(self.ok(self.leave(card, 'out-1', 'in-1', 1))['exit_node'], 1)
        self.ok(self.check_in(card, 'L'))
        # Reusing an old request id is a conflict; a new term is allowed.
        self.assertEqual(self.enter(card, 'in-1'),
                         (409, {'error': 'request_conflict'}))
        second = self.ok(self.enter(card, 'in-2', edge='return'))
        self.assertEqual(second, {'passage_id': 'in-2', 'edge': 'return',
                                  'from': 1, 'to': 0})
        view = self.ok(self.read_card(card))
        self.assertEqual(view['passage']['passage_id'], 'in-2')
        self.assertEqual(view['passage']['phase'], 'inside')

    def test_resume_node_clears_after_next_checkin(self):
        self.ok(self.publish_named('both'))
        definition = next(item for item in sample('passage.json')['revisions']
                         if item['revision'] == 'both')
        graph = deepcopy(definition)
        graph['revision'] = 'three'
        graph['checkpoints'] = {'P': 0, 'L': 1, 'T': 2}
        self.ok(self.request('POST', '/revisions', graph))
        card = self.ok(self.issue('three', ['P', 'L', 'T']))['id']
        self.ok(self.check_in(card, 'P'))
        self.ok(self.enter(card, 'in-1'))
        self.assertEqual(self.ok(self.leave(card, 'out-1', 'in-1', 1))['exit_node'], 1)
        self.assertEqual(self.ok(self.read_card(card))['passage']['resume_node'], 1)
        self.ok(self.check_in(card, 'L'))
        view = self.ok(self.read_card(card))
        self.assertIsNone(view['passage']['resume_node'])
        self.assertEqual(view['passage']['exit_node'], 1)


class RecoveryPassageTests(PassageCase):
    exit_policy = 'all'

    def test_hall_failure_during_real_take_down_recovers_by_original_id(self):
        from tests.support import HandoffControl
        card = self.prepared_card('return-only')
        self.assertEqual(self.close_door('E', 'take')[0], 202)
        self.ok(self.leave(card, 'exit-1', 'enter-1', 0))
        # The hall write fails once; the reserved order stays unconfirmed.
        self.failures.hall_once = 'east'
        self.assertEqual(self.close_door('E', 'take'),
                         (503, {'error': 'storage_unavailable'}))
        # The preview already reflects the physical door once the hall committed,
        # but the order query still reports pending until confirmation.
        self.reopen()
        self.assertEqual(self.lookup('take'), (409, {'error': 'order_pending'}))
        receipt = self.ok(self.close_door('E', 'take'))
        self.assertEqual(receipt, {'request_id': 'take', 'hall': 'east',
                                   'door_id': 'E', 'action_id': 'east:1'})
        self.assertEqual(self.ok(self.lookup('take')), receipt)
        self.assertEqual(self.actual_doors(), {'E': False, 'W': True})

    def test_lost_reply_recovers_original_hall_action(self):
        from tests.support import HandoffControl
        card = self.prepared_card('return-only')
        self.assertEqual(self.close_door('E', 'take')[0], 202)
        self.ok(self.leave(card, 'exit-1', 'enter-1', 0))
        wire = HandoffControl()
        wire.drop_reply_once = True
        self.runtime.floor.send_close = wire.wrap(self.runtime.floor.execute_at_hall)
        self.assertEqual(self.close_door('E', 'take'),
                         (503, {'error': 'hall_unavailable'}))
        self.assertIsNotNone(wire.lost_reply)
        self.reopen()
        # Re-investing the same take-down id claims the original hall action.
        receipt = self.ok(self.close_door('E', 'take'))
        self.assertEqual(receipt, {
            'request_id': 'take', 'hall': 'east', 'door_id': 'E',
            'action_id': wire.lost_reply.action_id})
        self.assertEqual(self.action_count('east'), 1)

    def test_reopen_after_completed_take_down(self):
        card = self.prepared_card('both')
        self.assertEqual(self.close_door('E', 'take')[1]['exit_nodes'], [0, 1])
        self.ok(self.leave(card, 'exit-1', 'enter-1', 0))
        receipt = self.ok(self.close_door('E', 'take'))
        card_before = self.read_card(card)
        self.reopen(self.config)
        self.assertEqual(self.actual_doors(), {'E': False, 'W': True})
        self.assertEqual(self.ok(self.lookup('take')), receipt)
        self.assertEqual(self.read_card(card), card_before)
        # A second take-down of the same door is rejected as already closed.
        self.assertEqual(self.close_door('E', 'again'),
                         (409, {'error': 'door_already_closed'}))


class OrdinaryVenuePassageTests(PassageCase):
    config_name = 'passage.json'

    def start(self):
        # A venue without passage_door keeps the README operating mode.
        self.config = {'halls': ['east', 'west'], 'doors': {'E': 'east', 'W': 'west'}}
        from desks.bootstrap import initialize_venue
        self.runtime = initialize_venue(
            self.root, self.config,
            before_hall_commit=self.failures.before_hall_commit,
            before_confirmation=self.failures.before_confirmation)
        try:
            self.server = self.runtime.http_server(('127.0.0.1', 0), quiet=True)
        except BaseException:
            self.runtime.close()
            self.runtime = None
            raise
        from threading import Thread
        self.worker = Thread(target=self.server.serve_forever,
                            kwargs={'poll_interval': 0.01}, daemon=True)
        self.worker.start()

    def test_passage_endpoint_absent_and_card_view_unchanged(self):
        self.ok(self.publish_named('return-only'))
        card = self.ok(self.issue('return-only', ['P', 'T']))['id']
        self.assertEqual(self.request('POST', f'/cards/{card}/passage',
                                      {'action': 'enter', 'request_id': 'x', 'edge': 'entry'}),
                         (404, {'error': 'endpoint_not_found'}))
        view = self.ok(self.read_card(card))
        self.assertNotIn('passage', view)
