import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import re
import sqlite3

from desks.floor_service import FloorService
from desks.http_api import create_http_server
from desks.reception import ReceptionDesk
from desks.visitor import VisitorDesk
from floor.doors import DoorDirectory
from floor.hall_store import HallStore
from operations.order_store import OrderStore
from operations.passage_flow import PassageSettings
from routes.revisions import RevisionStore
from routes.route_query import RouteQuery
from routes.topology import valid_name
from visits.card_store import CardStore
from visits.passage import PassageStore


@dataclass
class VenueRuntime:
    db: sqlite3.Connection
    directory: DoorDirectory
    orders: OrderStore
    cards: CardStore
    passages: PassageStore
    reception: ReceptionDesk
    visitor: VisitorDesk
    floor: FloorService
    passage_settings: PassageSettings | None

    def http_server(self, address, *, quiet=False):
        return create_http_server(address, self.reception, self.visitor, self.floor, quiet=quiet)

    def close(self):
        self.db.close()


def _validate_config(config):
    if not isinstance(config, dict) or set(config) - {
            'halls', 'doors', 'passage_door', 'passage_exit'}:
        raise ValueError('invalid_venue_config')
    if {'halls', 'doors'} - set(config):
        raise ValueError('invalid_venue_config')
    halls, doors = config['halls'], config['doors']
    if not isinstance(halls, list) or len(halls) != 2:
        raise ValueError('invalid_venue_config')
    if any(not isinstance(hall, str) or re.fullmatch(r'[a-z][a-z0-9_-]{0,63}', hall) is None
           for hall in halls) or halls[0] == halls[1]:
        raise ValueError('invalid_venue_config')
    if not isinstance(doors, dict) or any(not valid_name(door) or hall not in halls
                                          for door, hall in doors.items()):
        raise ValueError('invalid_venue_config')
    passage_door = config.get('passage_door')
    if passage_door is not None:
        if not valid_name(passage_door) or passage_door not in doors:
            raise ValueError('invalid_venue_config')
    exit_policy = config.get('passage_exit', 'all')
    if not (exit_policy == 'all' or type(exit_policy) is int):
        raise ValueError('invalid_venue_config')
    passage_settings = None
    if passage_door is not None:
        passage_settings = PassageSettings(passage_door, exit_policy)
    return sorted(halls), doors, passage_settings


def _bind_halls(db, halls):
    encoded = json.dumps(halls)
    with db:
        db.execute('''CREATE TABLE IF NOT EXISTS venue_settings (
            name TEXT PRIMARY KEY, value TEXT NOT NULL
        )''')
        db.execute("INSERT INTO venue_settings VALUES ('halls', ?) ON CONFLICT(name) DO NOTHING", (encoded,))
        row = db.execute("SELECT value FROM venue_settings WHERE name = 'halls'").fetchone()
        if row[0] != encoded:
            raise ValueError('venue_hall_conflict')


def _bind_setting(db, name, value):
    encoded = json.dumps(value)
    with db:
        db.execute('INSERT INTO venue_settings VALUES (?, ?) ON CONFLICT(name) DO NOTHING',
                   (name, encoded))
        row = db.execute('SELECT value FROM venue_settings WHERE name = ?', (name,)).fetchone()
        if row[0] != encoded:
            raise ValueError('venue_passage_conflict')


def initialize_venue(root, config, *, before_hall_commit=None, before_confirmation=None) -> VenueRuntime:
    hall_names, seed_doors, passage_settings = _validate_config(config)
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(root / 'desk.sqlite3', check_same_thread=False)
    try:
        db.execute('PRAGMA foreign_keys = ON')
        _bind_halls(db, hall_names)
        if passage_settings is not None:
            _bind_setting(db, 'passage_door', passage_settings.door_id)
            _bind_setting(db, 'passage_exit', passage_settings.exit_policy)
        halls = {}
        for name in hall_names:
            hall = HallStore(name, root / f'hall-{name}.sqlite3', before_hall_commit)
            hall.initialize()
            halls[name] = hall
        directory = DoorDirectory(halls)
        directory.register_seed_doors(seed_doors)
        revisions = RevisionStore(db)
        routes = RouteQuery(revisions)
        cards = CardStore(db)
        passages = PassageStore(db)
        orders = OrderStore(db, before_confirmation)
        reception = ReceptionDesk(revisions, routes, cards, directory, passages, passage_settings)
        visitor = VisitorDesk(cards, passages, passage_settings)
        floor = FloorService(directory, routes, cards, orders, passages, passage_settings)
        visitor.passage_flow = floor.passage_flow
        return VenueRuntime(db, directory, orders, cards, passages,
                            reception, visitor, floor, passage_settings)
    except BaseException:
        db.close()
        raise


def main():
    parser = argparse.ArgumentParser(description='Serve the craft museum guide desk on loopback.')
    parser.add_argument('--state', required=True, type=Path)
    parser.add_argument('--config', required=True, type=Path)
    parser.add_argument('--port', type=int, default=8000)
    args = parser.parse_args()
    try:
        with args.config.open(encoding='utf-8') as source:
            config = json.load(source)
        runtime = initialize_venue(args.state, config)
    except (OSError, ValueError, sqlite3.Error) as error:
        parser.exit(1, f'Venue initialization failed: {error}\n')
    try:
        with runtime.http_server(('127.0.0.1', args.port)) as server:
            print(f'Guide desk listening on 127.0.0.1:{server.server_port}', flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
    finally:
        runtime.close()


if __name__ == '__main__':
    main()
