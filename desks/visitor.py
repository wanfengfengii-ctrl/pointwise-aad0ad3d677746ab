from visits.checkin import record_checkin
from visits.finish import finish_card


def _card_view(card):
    return {'id': card.id, 'revision': card.revision, 'checkpoints': list(card.checkpoints),
            'checkins': list(card.checkins), 'next_checkpoint': card.next_checkpoint,
            'finished': card.finished}


class VisitorDesk:
    def __init__(self, cards):
        self.cards = cards

    def check_in(self, card_id, checkpoint):
        progress = record_checkin(self.cards, card_id, checkpoint)
        return {'id': progress.card_id, 'reached': progress.reached,
                'next_checkpoint': progress.next_checkpoint}

    def finish(self, card_id):
        return _card_view(finish_card(self.cards, card_id))

    def get_card(self, card_id):
        return _card_view(self.cards.get(card_id))
