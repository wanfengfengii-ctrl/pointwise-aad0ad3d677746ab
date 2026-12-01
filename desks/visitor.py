from operations.passage_flow import PassageFlow
from visits.checkin import record_checkin
from visits.finish import finish_card


def _card_view(card, passage_view=None):
    view = {'id': card.id, 'revision': card.revision, 'checkpoints': list(card.checkpoints),
            'checkins': list(card.checkins), 'next_checkpoint': card.next_checkpoint,
            'finished': card.finished}
    if passage_view is not None:
        view['passage'] = passage_view
    return view


class VisitorDesk:
    def __init__(self, cards, passages=None, passage_settings=None, passage_flow=None):
        self.cards = cards
        self.passages = passages
        self.passage_settings = passage_settings
        self.passage_flow = passage_flow

    def _require_passage(self) -> PassageFlow:
        if self.passage_flow is None:
            raise ValueError('endpoint_not_found')
        return self.passage_flow

    def check_in(self, card_id, checkpoint):
        if self.passages is not None:
            term = self.passages.latest(card_id)
            if term is not None and term.inside:
                raise ValueError('checkin_out_of_order')
        progress = record_checkin(self.cards, card_id, checkpoint)
        return {'id': progress.card_id, 'reached': progress.reached,
                'next_checkpoint': progress.next_checkpoint}

    def finish(self, card_id):
        card = finish_card(self.cards, card_id)
        return _card_view(card, self._passage_view(card))

    def get_card(self, card_id):
        card = self.cards.get(card_id)
        return _card_view(card, self._passage_view(card))

    def _passage_view(self, card):
        if self.passage_flow is None:
            return None
        return self.passage_flow.card_passage_view(card)

    def passage(self, card_id, body):
        flow = self._require_passage()
        action = body['action']
        if action == 'enter':
            return flow.enter(card_id, body['request_id'], body['edge'])
        if action == 'exit':
            return flow.exit(card_id, body['request_id'], body['passage_id'], body['exit_node'])
        raise ValueError('invalid_body')
