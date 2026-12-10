"""Minimal JSON HTTP transport for a local work station."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from urllib.parse import urlsplit

from sandcard.inventory.contracts import CardFault
from sandcard.inventory.service import canonical

_MAX_REQUEST = 2 * 1024 * 1024


def status(error):
    if error.code.endswith("-missing") or error.code == "unknown-route":
        return 404
    if error.code.endswith("-conflict") or error.code == "awaiting-tiles":
        return 409
    if error.code == "body-size":
        return 413
    if error.code == "bad-json":
        return 400
    return 422


def no_duplicate_keys(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"duplicate JSON key {key}")
        obj[key] = value
    return obj


def finite_json_constant(token):
    raise ValueError(f"non-finite JSON number {token}")


def parse_document(raw):
    try:
        return json.loads(raw, object_pairs_hook=no_duplicate_keys, parse_constant=finite_json_constant) if raw else {}
    except (UnicodeError, ValueError, RecursionError) as error:
        raise CardFault("bad-json", "request must be valid JSON") from error


class DeskRequest(BaseHTTPRequestHandler):
    def _write(self, code, payload):
        body = canonical(payload)
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _body(self):
        length = self.headers.get("Content-Length", "0")
        if not length.isascii() or not length.isdigit() or len(length) > 9:
            raise CardFault("bad-json", "invalid Content-Length")
        requested = int(length)
        if requested > _MAX_REQUEST:
            raise CardFault("body-size", "scanner submission exceeds 2 MiB")
        contents = self.rfile.read(requested)
        if len(contents) != requested:
            raise CardFault("bad-json", "body ended before Content-Length")
        return parse_document(contents)

    def _desk_action(self, body=None):
        return self.server.station.request(self.command, urlsplit(self.path).path, body)

    def do_GET(self):
        try:
            result = self._desk_action()
        except CardFault as error:
            self._write(status(error), error.as_dict())
        else:
            self._write(200, result)

    def do_POST(self):
        try:
            result = self._desk_action(self._body())
        except CardFault as error:
            self._write(status(error), error.as_dict())
        else:
            self._write(200, result)

    def log_message(self, fmt, *args):
        if not self.server.quiet:
            super().log_message(fmt, *args)


class DeskServer(ThreadingHTTPServer):
    def __init__(self, address, station, quiet=False):
        self.station = station
        self.quiet = quiet
        super().__init__(address, DeskRequest)
