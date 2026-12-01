from floor.door_view import read_door_snapshot
from operations.confirmation import current_open_doors
from operations.passage_flow import effective_open_doors
from visits.issue import issue_card


class ReceptionDesk:
    def __init__(self, revisions, routes, cards, directory, passages=None, passage_settings=None):
        self.revisions = revisions
        self.routes = routes
        self.cards = cards
        self.directory = directory
        self.passages = passages
        self.passage_settings = passage_settings

    def _open_doors(self):
        if self.passages is not None and self.passage_settings is not None:
            return effective_open_doors(self.directory, self.passages)
        return current_open_doors(self.directory)

    def publish_revision(self, revision_id, definition):
        known_doors = read_door_snapshot(self.directory).registered
        revision = self.revisions.publish(revision_id, definition, known_doors)
        return {'revision': revision.id}

    def preview_route(self, revision_id, start, end):
        path = self.routes.preview(revision_id, start, end, self._open_doors())
        return {'edges': list(path.edges), 'metres': path.metres}

    def issue_card(self, revision_id, checkpoints):
        card = issue_card(self.cards, self.routes, revision_id, checkpoints, self._open_doors())
        return {'id': card.id, 'revision': card.revision, 'checkpoints': list(card.checkpoints)}
