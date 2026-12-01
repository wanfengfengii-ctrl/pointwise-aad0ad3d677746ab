from dataclasses import dataclass
from itertools import pairwise

from visits.card_store import CardStore, VisitCard


@dataclass(frozen=True)
class RemainingLegs:
    card_id: str
    revision: str
    pairs: tuple[tuple[str, str], ...]


def remaining_legs(card: VisitCard) -> RemainingLegs:
    start = max(0, card.next_index - 1)
    pairs = () if card.finished else tuple(pairwise(card.checkpoints[start:]))
    return RemainingLegs(card.id, card.revision, pairs)


def active_commitments(cards: CardStore) -> tuple[RemainingLegs, ...]:
    return tuple(remaining_legs(card) for card in cards.list_unfinished())
