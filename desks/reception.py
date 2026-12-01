from floor.door_view import read_door_snapshot
from operations.confirmation import current_open_doors
from visits.issue import issue_card


class ReceptionDesk:
    def __init__(self, revisions, routes, cards, directory):
        self.revisions = revisions
        self.routes = routes
        self.cards = cards
        self.directory = directory

    def publish_revision(self, revision_id, definition):
        known_doors = read_door_snapshot(self.directory).registered
        revision = self.revisions.publish(revision_id, definition, known_doors)
        return {'revision': revision.id}

    def preview_route(self, revision_id, start, end):
        path = self.routes.preview(revision_id, start, end, current_open_doors(self.directory))
        return {'edges': list(path.edges), 'metres': path.metres}

    def issue_card(self, revision_id, checkpoints):
        card = issue_card(self.cards, self.routes, revision_id, checkpoints,
                          current_open_doors(self.directory))
        return {'id': card.id, 'revision': card.revision, 'checkpoints': list(card.checkpoints)}
