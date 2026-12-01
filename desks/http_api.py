from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import sqlite3
from urllib.parse import parse_qs, unquote, urlsplit

from operations.passage_flow import PendingAcceptance
from routes.topology import valid_name


_MAX_BODY = 1024 * 1024
_ERRORS = {
    'invalid_json': 400, 'invalid_body': 400, 'invalid_query': 400,
    'invalid_revision': 400, 'invalid_topology': 400, 'invalid_nodes': 400,
    'invalid_checkpoints': 400, 'invalid_edge': 400, 'invalid_edge_id': 400,
    'invalid_edge_endpoint': 400, 'invalid_metres': 400, 'unknown_checkpoint': 400,
    'unknown_revision': 404, 'unknown_endpoint': 404, 'no_route': 404,
    'unknown_card': 404, 'unknown_order': 404, 'unknown_door': 404,
    'unknown_hall': 404, 'endpoint_not_found': 404,
    'unknown_edge': 404, 'unknown_passage': 404,
    'revision_conflict': 409, 'unreachable_card': 409, 'card_finished': 409,
    'checkin_out_of_order': 409, 'checkpoints_incomplete': 409, 'unsafe_close': 409,
    'request_conflict': 409, 'door_already_closed': 409, 'order_pending': 409,
    'passage_conflict': 409,
    'body_too_large': 413, 'receipt_mismatch': 502, 'receipt_pending': 503,
}


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate JSON member')
        result[key] = value
    return result


def _invalid_constant(value):
    raise ValueError(f'invalid JSON constant {value}')


def _name(value):
    if not valid_name(value):
        raise ValueError('invalid_body')
    return value


class VenueHTTPHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self._serve(self._get)

    def do_POST(self):
        self._serve(self._post)

    def log_message(self, message, *args):
        if not self.server.quiet:
            super().log_message(message, *args)

    def _serve(self, dispatch):
        try:
            url = urlsplit(self.path)
            if not url.path.startswith('/') or url.netloc or url.scheme:
                raise ValueError('endpoint_not_found')
            parts = [unquote(part) for part in url.path[1:].split('/')]
            if any(not part for part in parts):
                raise ValueError('endpoint_not_found')
            status, payload = 200, dispatch(parts, url.query)
        except PendingAcceptance as pending:
            status, payload = 202, pending.payload
        except sqlite3.Error:
            status, payload = 503, {'error': 'storage_unavailable'}
        except ConnectionError:
            status, payload = 503, {'error': 'hall_unavailable'}
        except ValueError as error:
            code = str(error)
            if code not in _ERRORS:
                self.log_error('Request failed: %s', error)
                code = 'internal_error'
            status, payload = _ERRORS.get(code, 500), {'error': code}
        data = json.dumps(payload, ensure_ascii=True).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _body(self, required):
        try:
            length = int(self.headers.get('Content-Length', '0'))
        except ValueError as error:
            raise ValueError('invalid_body') from error
        if length < 0:
            raise ValueError('invalid_body')
        if length > _MAX_BODY:
            raise ValueError('body_too_large')
        raw = self.rfile.read(length)
        if len(raw) != length:
            raise ValueError('invalid_body')
        try:
            data = json.loads(raw.decode('utf-8'), object_pairs_hook=_object,
                              parse_constant=_invalid_constant) if raw else {}
        except (ValueError, RecursionError) as error:
            raise ValueError('invalid_json') from error
        if not isinstance(data, dict) or set(data) != required:
            raise ValueError('invalid_body')
        return data

    def _get(self, parts, query):
        if len(parts) == 2 and parts[0] == 'routes':
            try:
                fields = parse_qs(query, keep_blank_values=True, strict_parsing=True, max_num_fields=2)
            except ValueError as error:
                raise ValueError('invalid_query') from error
            if set(fields) != {'start', 'end'} or any(len(values) != 1 or not valid_name(values[0])
                                                     for values in fields.values()):
                raise ValueError('invalid_query')
            return self.server.reception.preview_route(parts[1], fields['start'][0], fields['end'][0])
        if query:
            raise ValueError('invalid_query')
        match parts:
            case ['cards', card_id]:
                return self.server.visitor.get_card(card_id)
            case ['door-orders', request_id]:
                return self.server.floor.lookup_order(request_id)
        raise ValueError('endpoint_not_found')

    def _post(self, parts, query):
        if query:
            raise ValueError('invalid_query')
        match parts:
            case ['revisions']:
                body = self._body({'revision', 'nodes', 'checkpoints', 'edges'})
                return self.server.reception.publish_revision(body.pop('revision'), body)
            case ['cards']:
                body = self._body({'revision', 'checkpoints'})
                return self.server.reception.issue_card(_name(body['revision']), body['checkpoints'])
            case ['cards', card_id, 'checkin']:
                body = self._body({'checkpoint'})
                return self.server.visitor.check_in(card_id, _name(body['checkpoint']))
            case ['cards', card_id, 'passage']:
                body = self._passage_body()
                return self.server.visitor.passage(card_id, body)
            case ['cards', card_id, 'finish']:
                self._body(set())
                return self.server.visitor.finish(card_id)
            case ['doors', door_id, 'close']:
                body = self._body({'request_id'})
                return self.server.floor.submit_close(door_id, _name(body['request_id']))
        raise ValueError('endpoint_not_found')

    def _passage_body(self):
        try:
            length = int(self.headers.get('Content-Length', '0'))
        except ValueError as error:
            raise ValueError('invalid_body') from error
        if length <= 0 or length > _MAX_BODY:
            raise ValueError('body_too_large' if length > _MAX_BODY else 'invalid_body')
        raw = self.rfile.read(length)
        if len(raw) != length:
            raise ValueError('invalid_body')
        try:
            body = json.loads(raw.decode('utf-8'), object_pairs_hook=_object,
                              parse_constant=_invalid_constant)
        except (ValueError, RecursionError) as error:
            raise ValueError('invalid_json') from error
        if not isinstance(body, dict):
            raise ValueError('invalid_body')
        action = body.get('action')
        if not isinstance(action, str):
            raise ValueError('invalid_body')
        if action == 'enter':
            required = {'action', 'request_id', 'edge'}
        elif action == 'exit':
            required = {'action', 'request_id', 'passage_id', 'exit_node'}
        else:
            raise ValueError('invalid_body')
        if set(body) != required:
            raise ValueError('invalid_body')
        if not isinstance(body['request_id'], str) or not valid_name(body['request_id']):
            raise ValueError('invalid_body')
        if action == 'enter':
            if not isinstance(body['edge'], str) or not valid_name(body['edge']):
                raise ValueError('invalid_body')
        else:
            if not isinstance(body['passage_id'], str) or not valid_name(body['passage_id']):
                raise ValueError('invalid_body')
            if type(body['exit_node']) is not int:
                raise ValueError('invalid_body')
        return body


class _VenueHTTPServer(HTTPServer):
    def __init__(self, address, reception, visitor, floor, quiet):
        self.reception = reception
        self.visitor = visitor
        self.floor = floor
        self.quiet = quiet
        super().__init__(address, VenueHTTPHandler)


def create_http_server(address, reception, visitor, floor, *, quiet=False):
    # One venue serves requests serially. Hall writes and desk writes still have separate commits.
    return _VenueHTTPServer(address, reception, visitor, floor, quiet)
