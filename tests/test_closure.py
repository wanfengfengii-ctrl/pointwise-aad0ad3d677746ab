from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict

from desks.bootstrap import initialize_venue
from operations.confirmation import confirm_online_action
from tests.support import HandoffControl, VenueCase, revision, sample


class ClosureTests(VenueCase):
    def morning_card(self):
        self.ok(self.publish(sample('morning.json')))
        return self.ok(self.issue('morning', ['P', 'Q', 'T']))['id']

    def test_online_close_with_detour(self):
        card = self.morning_card()
        self.ok(self.check_in(card, 'P'))
        before = self.ok(self.preview('morning', 'P', 'Q'))
        self.assertEqual(before, {'edges': ['a', 'b'], 'metres': 4})
        receipt = self.ok(self.close_door('E', 'online-1'))
        self.assertEqual(receipt, {'request_id': 'online-1', 'hall': 'east', 'door_id': 'E', 'action_id': 'east:1'})
        self.assertEqual(self.ok(self.lookup('online-1')), receipt)
        self.assertEqual(asdict(self.actual_receipt('east', 'online-1')), receipt)
        self.assertEqual(self.actual_doors(), {'E': False, 'W': True})
        self.assertEqual(self.ok(self.preview('morning', 'P', 'Q')), {'edges': ['c', 'd'], 'metres': 6})
        self.ok(self.check_in(card, 'Q'))
        self.ok(self.check_in(card, 'T'))
        self.assertEqual(self.ok(self.finish(card))['checkins'], ['P', 'Q', 'T'])

    def test_shared_door_and_tie_after_close(self):
        graph = revision('shared', {'P': 0, 'T': 3}, [
            ('e1', 0, 3, 2, 'E'), ('e2', 0, 3, 3, 'E'),
            ('a', 0, 1, 2, 'W'), ('z', 1, 3, 2, None),
            ('b', 0, 2, 1, 'W'), ('c', 2, 3, 3, None),
        ])
        self.ok(self.publish(graph))
        card = self.ok(self.issue('shared', ['P', 'T']))['id']
        self.assertEqual(self.ok(self.preview('shared', 'P', 'T')), {'edges': ['e1'], 'metres': 2})
        receipt = self.ok(self.close_door('E', 'shared-e'))
        self.assertEqual(self.ok(self.lookup('shared-e')), receipt)
        self.assertEqual(self.ok(self.preview('shared', 'P', 'T')), {'edges': ['a', 'z'], 'metres': 4})
        self.ok(self.check_in(card, 'P'))
        self.ok(self.check_in(card, 'T'))
        self.assertTrue(self.ok(self.finish(card))['finished'])

    def test_block_only_remaining_path(self):
        card = self.morning_card()
        self.ok(self.check_in(card, 'P'))
        self.ok(self.close_door('E', 'first'))
        before = self.read_card(card)
        self.assertEqual(self.close_door('W', 'too-far'), (409, {'error': 'unsafe_close'}))
        self.assertEqual(self.lookup('too-far'), (404, {'error': 'unknown_order'}))
        self.assertEqual(self.actual_doors(), {'E': False, 'W': True})
        self.assertEqual(self.action_count('west'), 0)
        self.assertEqual(self.read_card(card), before)

    def test_protect_future_leg_in_cards_own_revision(self):
        graph = revision('three', {'P': 0, 'Q': 1, 'T': 2}, [
            ('pq', 0, 1, 2, None), ('qt', 1, 2, 3, 'E'),
        ])
        self.ok(self.publish(graph))
        card = self.ok(self.issue('three', ['P', 'Q', 'T']))['id']
        self.ok(self.check_in(card, 'P'))
        before = self.read_card(card)
        graph['revision'] = 'newer'
        graph['edges'][1]['door'] = 'W'
        self.ok(self.publish(graph))
        self.assertEqual(self.close_door('E', 'future'), (409, {'error': 'unsafe_close'}))
        self.assertEqual(self.read_card(card), before)
        self.assertEqual(self.actual_doors(), {'E': True, 'W': True})
        self.assertIsNone(self.actual_receipt('east', 'future'))
        self.assertEqual(self.ok(self.preview('three', 'Q', 'T')), {'edges': ['qt'], 'metres': 3})

    def test_completed_prefix_and_last_stop_do_not_block_closure(self):
        graph = revision('prefix', {'P': 0, 'Q': 1, 'T': 2}, [
            ('pq', 0, 1, 2, 'E'), ('qt', 1, 2, 3, 'W'),
        ])
        self.ok(self.publish(graph))
        card = self.ok(self.issue('prefix', ['P', 'Q', 'T']))['id']
        self.ok(self.check_in(card, 'P'))
        self.ok(self.check_in(card, 'Q'))
        self.ok(self.close_door('E', 'old-leg'))
        self.assertEqual(self.preview('prefix', 'P', 'Q'), (404, {'error': 'no_route'}))
        self.ok(self.check_in(card, 'T'))
        self.ok(self.close_door('W', 'last-leg'))
        self.assertTrue(self.ok(self.finish(card))['finished'])
        self.assertEqual(self.actual_doors(), {'E': False, 'W': False})

    def test_write_failure_and_retry(self):
        self.morning_card()
        self.failures.hall_once = 'east'
        self.assertEqual(self.close_door('E', 'retry'), (503, {'error': 'storage_unavailable'}))
        self.reopen()
        self.assertEqual(self.actual_doors(), {'E': True, 'W': True})
        self.assertIsNone(self.actual_receipt('east', 'retry'))
        self.assertEqual(self.action_count('east'), 0)
        self.assertEqual(self.lookup('retry'), (409, {'error': 'order_pending'}))
        self.assertEqual(self.runtime.orders.confirmed_door_actions(), {})
        self.assertEqual(self.close_door('W', 'retry'), (409, {'error': 'request_conflict'}))
        receipt = self.ok(self.close_door('E', 'retry'))
        self.assertEqual(self.ok(self.lookup('retry')), asdict(self.actual_receipt('east', 'retry')))
        self.assertEqual(self.ok(self.close_door('E', 'retry')), receipt)
        self.assertEqual(self.action_count('east'), 1)

    def test_reply_loss_recovers_original_receipt(self):
        card = self.morning_card()
        wire = HandoffControl()
        wire.drop_reply_once = True
        self.runtime.floor.send_close = wire.wrap(self.runtime.floor.execute_at_hall)
        self.assertEqual(self.close_door('E', 'lost'), (503, {'error': 'hall_unavailable'}))
        self.assertIsNotNone(wire.lost_reply)
        self.reopen()
        self.assertEqual(self.ok(self.preview('morning', 'P', 'T')), {'edges': ['c', 'd', 'e'], 'metres': 9})
        self.assertEqual(self.lookup('lost'), (409, {'error': 'order_pending'}))
        self.assertEqual(self.runtime.orders.confirmed_door_actions(), {})
        self.assertEqual(self.issue('morning', ['T', 'P']), (409, {'error': 'unreachable_card'}))
        self.assertEqual(self.close_door('E', 'another'), (409, {'error': 'door_already_closed'}))
        self.assertEqual(self.lookup('another'), (404, {'error': 'unknown_order'}))
        self.assertEqual(self.ok(self.close_door('E', 'lost')), asdict(wire.lost_reply))
        self.assertEqual(self.runtime.orders.confirmed_door_actions(), {'E': wire.lost_reply.action_id})
        self.assertEqual(self.close_door('W', 'lost'), (409, {'error': 'request_conflict'}))
        self.assertEqual(self.action_count('east'), 1)
        self.assertEqual(self.ok(self.read_card(card))['next_checkpoint'], 'P')

    def test_missing_delivery_rechecks_present_commitments(self):
        self.ok(self.publish(revision('one', {'P': 0, 'T': 1}, [('e', 0, 1, 3, 'E')])))
        wire = HandoffControl()
        wire.drop_request_once = True
        self.runtime.floor.send_close = wire.wrap(self.runtime.floor.execute_at_hall)
        self.assertEqual(self.close_door('E', 'undelivered'), (503, {'error': 'hall_unavailable'}))
        self.reopen()
        card = self.ok(self.issue('one', ['P', 'T']))['id']
        self.assertEqual(self.close_door('E', 'undelivered'), (409, {'error': 'unsafe_close'}))
        self.assertEqual(self.lookup('undelivered'), (409, {'error': 'order_pending'}))
        self.assertIsNone(self.actual_receipt('east', 'undelivered'))
        self.ok(self.check_in(card, 'P'))
        self.ok(self.check_in(card, 'T'))
        self.ok(self.finish(card))
        self.ok(self.close_door('E', 'undelivered'))
        self.assertEqual(self.action_count('east'), 1)

    def test_confirmation_failure_and_mismatched_receipt(self):
        self.ok(self.publish(sample('morning.json')))
        self.failures.confirmation_once = True
        self.assertEqual(self.close_door('E', 'desk-failed'), (503, {'error': 'storage_unavailable'}))
        self.reopen()
        self.assertEqual(self.lookup('desk-failed'), (409, {'error': 'order_pending'}))
        self.assertEqual(self.actual_doors(), {'E': False, 'W': True})
        other = self.ok(self.close_door('W', 'other-hall'))
        order = self.runtime.orders.get('desk-failed')
        self.assertEqual(other['hall'], 'west')
        with self.assertRaisesRegex(ValueError, '^receipt_mismatch$'):
            confirm_online_action(self.runtime.orders, order, self.actual_receipt('west', 'other-hall'))
        self.assertEqual(self.lookup('desk-failed'), (409, {'error': 'order_pending'}))
        self.assertEqual(self.ok(self.close_door('E', 'desk-failed')),
                         asdict(self.actual_receipt('east', 'desk-failed')))
        self.assertEqual(self.action_count('east'), 1)

    def test_held_delivery_runs_only_after_release(self):
        self.morning_card()
        wire = HandoffControl()
        wire.hold_next = True
        self.runtime.floor.send_close = wire.wrap(self.runtime.floor.execute_at_hall)
        with ThreadPoolExecutor(max_workers=1) as pool:
            close = pool.submit(self.close_door, 'E', 'held')
            try:
                self.assertTrue(wire.arrived.wait(timeout=5))
                self.assertEqual(wire.held_args, ('east', 'E', 'held'))
                self.assertEqual(self.actual_doors(), {'E': True, 'W': True})
                self.assertIsNone(self.actual_receipt('east', 'held'))
                self.assertFalse(close.done())
            finally:
                wire.release.set()
            receipt = self.ok(close.result(timeout=5))
        self.assertEqual(self.ok(self.lookup('held')), receipt)
        self.assertEqual(self.actual_doors(), {'E': False, 'W': True})

    def test_reinitialize_preserves_work(self):
        card = self.morning_card()
        self.ok(self.check_in(card, 'P'))
        receipt = self.ok(self.close_door('E', 'persist'))
        before = self.read_card(card)
        self.reopen()
        self.assertEqual(self.read_card(card), before)
        self.assertEqual(self.ok(self.lookup('persist')), receipt)
        self.assertEqual(asdict(self.actual_receipt('east', 'persist')), receipt)
        self.assertEqual(self.actual_doors(), {'E': False, 'W': True})
        self.assertEqual(self.ok(self.preview('morning', 'P', 'T')), {'edges': ['c', 'd', 'e'], 'metres': 9})
        self.assertTrue((self.root / 'hall-east.sqlite3').is_file())
        self.assertTrue((self.root / 'hall-west.sqlite3').is_file())
        self.reopen({'halls': ['west', 'east'], 'doors': {'E': 'east', 'N': 'west'}})
        self.assertEqual(self.actual_doors(), {'E': False, 'W': True, 'N': True})
        self.stop()
        wrong = {'halls': ['east', 'west'], 'doors': {'Z': 'east', 'E': 'west'}}
        with self.assertRaisesRegex(ValueError, '^door_hall_conflict$'):
            initialize_venue(self.root, wrong)
        self.start()
        self.assertEqual(self.actual_doors(), {'E': False, 'W': True, 'N': True})
        self.assertEqual(self.runtime.directory.get('E').hall, 'east')
        self.assertEqual(self.ok(self.lookup('persist')), receipt)
        self.assertEqual(self.read_card(card), before)
