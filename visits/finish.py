from visits.card_store import CardStore, VisitCard


def finish_card(cards: CardStore, card_id: str) -> VisitCard:
    card = cards.get(card_id)
    if card.next_checkpoint is not None:
        raise ValueError('checkpoints_incomplete')
    if card.finished:
        return card
    return cards.mark_finished(card)
