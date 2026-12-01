from copy import deepcopy
from http.client import HTTPConnection
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import Event, Thread
import unittest
from urllib.parse import quote, urlencode

from desks.bootstrap import initialize_venue


_SAMPLES = Path(__file__).resolve().parents[1] / 'samples'


def sample(name):
    return json.loads((_SAMPLES / name).read_text(encoding='utf-8'))


def revision(name, stops, edges):
    return {
        'revision': name,
        'nodes': sorted(set(stops.values()) | {node for edge in edges for node in edge[1:3]}),
        'checkpoints': stops,
        'edges': [dict(zip(('id', 'from', 'to', 'metres', 'door'), edge, strict=True)) for edge in edges],
    }


class CommitFailures:
    def __init__(self):
        self.hall_once = None
        self.confirmation_once = False

    def before_hall_commit(self, hall):
        if self.hall_once == hall:
            self.hall_once = None
            raise sqlite3.OperationalError('one-shot hall commit failure')

    def before_confirmation(self, receipt):
        if self.confirmation_once:
            self.confirmation_once = False
            raise sqlite3.OperationalError('one-shot desk confirmation failure')


class HandoffControl:
    def __init__(self):
        self.hold_next = False
        self.drop_request_once = False
        self.drop_reply_once = False
        self.arrived = Event()
        self.release = Event()
        self.held_args = None
        self.lost_reply = None

    def wrap(self, deliver):
        def send(*args):
            if self.hold_next:
                self.hold_next = False
                self.held_args = args
                self.arrived.set()
                if not self.release.wait(timeout=8):
                    raise ConnectionError('held delivery timed out')
            if self.drop_request_once:
                self.drop_request_once = False
                raise ConnectionError('request lost before delivery')
            receipt = deliver(*args)
            if self.drop_reply_once:
                self.drop_reply_once = False
                self.lost_reply = receipt
                raise ConnectionError('reply lost after delivery')
            return receipt
        return send


class VenueCase(unittest.TestCase):
    def setUp(self):
        workdir = TemporaryDirectory()
        self.addCleanup(workdir.cleanup)
        self.root = Path(workdir.name)
        self.config = sample('venue.json')
        self.failures = CommitFailures()
        self.runtime = None
        self.addCleanup(self.stop)
        self.start()

    def start(self):
        self.runtime = initialize_venue(self.root, self.config,
                                         before_hall_commit=self.failures.before_hall_commit,
                                         before_confirmation=self.failures.before_confirmation)
        try:
            self.server = self.runtime.http_server(('127.0.0.1', 0), quiet=True)
        except BaseException:
            self.runtime.close()
            self.runtime = None
            raise
        self.worker = Thread(target=self.server.serve_forever, kwargs={'poll_interval': 0.01}, daemon=True)
        self.worker.start()

    def stop(self):
        if self.runtime is not None:
            self.server.shutdown()
            self.server.server_close()
            self.worker.join(timeout=5)
            self.runtime.close()
            self.runtime = None
            self.assertFalse(self.worker.is_alive())

    def reopen(self, config=None):
        self.stop()
        if config is not None:
            self.config = deepcopy(config)
        self.start()

    def request(self, method, path, payload=None):
        data = None if payload is None else json.dumps(payload).encode('utf-8')
        connection = HTTPConnection('127.0.0.1', self.server.server_port, timeout=10)
        try:
            connection.request(method, path, body=data, headers={'Content-Type': 'application/json'})
            response = connection.getresponse()
            return response.status, json.loads(response.read())
        finally:
            connection.close()

    def ok(self, response):
        status, payload = response
        self.assertEqual(status, 200, payload)
        return payload

    def publish(self, definition):
        return self.request('POST', '/revisions', definition)

    def preview(self, revision_id, start, end):
        query = urlencode({'start': start, 'end': end})
        return self.request('GET', f'/routes/{quote(revision_id, safe="")}?{query}')

    def issue(self, revision_id, checkpoints):
        return self.request('POST', '/cards', {'revision': revision_id, 'checkpoints': checkpoints})

    def read_card(self, card_id):
        return self.request('GET', f'/cards/{card_id}')

    def check_in(self, card_id, checkpoint):
        return self.request('POST', f'/cards/{card_id}/checkin', {'checkpoint': checkpoint})

    def finish(self, card_id):
        return self.request('POST', f'/cards/{card_id}/finish', {})

    def close_door(self, door, request_id):
        return self.request('POST', f'/doors/{quote(door, safe="")}/close', {'request_id': request_id})

    def lookup(self, request_id):
        return self.request('GET', f'/door-orders/{quote(request_id, safe="")}')

    def actual_doors(self):
        return {door.id: door.is_open for door in self.runtime.directory.list_doors()}

    def actual_receipt(self, hall, request_id):
        return self.runtime.floor.read_hall_receipt(hall, request_id)

    def action_count(self, hall):
        with self.runtime.directory.halls[hall].read_connection() as db:
            return db.execute('SELECT COUNT(*) FROM close_actions').fetchone()[0]

    def card_count(self):
        return self.runtime.db.execute('SELECT COUNT(*) FROM cards').fetchone()[0]
