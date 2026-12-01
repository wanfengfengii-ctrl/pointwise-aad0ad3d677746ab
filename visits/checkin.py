from dataclasses import dataclass

from visits.card_store import CardStore


@dataclass(frozen=True)
class CheckinProgress:
    card_id: str
    reached: str
    next_checkpoint: str | None


def record_checkin(cards: CardStore, card_id: str, checkpoint: str) -> CheckinProgress:
    card = cards.get(card_id)
    if card.finished:
        raise ValueError('card_finished')
    if card.next_checkpoint is None or checkpoint != card.next_checkpoint:
        raise ValueError('checkin_out_of_order')
    updated = cards.append_checkin(card, checkpoint)
    return CheckinProgress(updated.id, updated.checkins[-1], updated.next_checkpoint)
