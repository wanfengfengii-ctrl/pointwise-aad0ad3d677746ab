from copy import deepcopy

from tests.support import VenueCase, sample


class PassageCase(VenueCase):
    config_name = 'passage.json'
    exit_policy = None

    def start(self):
        layout = sample(self.config_name)
        self.config = deepcopy(layout['config'])
        if self.exit_policy is not None:
            self.config['passage_exit'] = self.exit_policy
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

    def publish_named(self, revision_id):
        layout = sample(self.config_name)
        definition = next(item for item in layout['revisions'] if item['revision'] == revision_id)
        return self.request('POST', '/revisions', definition)

    def enter(self, card, request_id, edge='entry'):
        return self.request('POST', f'/cards/{card}/passage',
                            {'action': 'enter', 'request_id': request_id, 'edge': edge})

    def leave(self, card, request_id, passage_id, exit_node):
        return self.request('POST', f'/cards/{card}/passage',
                            {'action': 'exit', 'request_id': request_id,
                             'passage_id': passage_id, 'exit_node': exit_node})

    def prepared_card(self, revision_id):
        self.ok(self.publish_named(revision_id))
        card = self.ok(self.issue(revision_id, ['P', 'T']))['id']
        self.assertEqual(self.ok(self.check_in(card, 'P'))['next_checkpoint'], 'T')
        self.assertEqual(self.ok(self.enter(card, 'enter-1')),
                         {'passage_id': 'enter-1', 'edge': 'entry', 'from': 0, 'to': 1})
        return card
