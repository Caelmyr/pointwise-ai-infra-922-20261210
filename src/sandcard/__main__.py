"""The offline sample card console."""
import argparse
import json
import os
from pathlib import Path
import sys

from sandcard.cassette.service import copy_frame
from sandcard.exercises import bench, demo, fuzz
from sandcard.inventory.contracts import CardFault
from sandcard.inventory.service import exact_int
from sandcard.readers.service import mount_file
from sandcard.socketdesk import DeskServer, parse_document
from sandcard.station import Station


def arguments(argv):
    parser = argparse.ArgumentParser(prog="sandcard")
    parser.add_argument("--root", type=Path, default=Path(os.environ.get("SANDCARD_ROOT", "./var/cards")))
    modes = parser.add_subparsers(dest="command", required=True)
    modes.add_parser("demo", help="exercise existing intake, stamping and picklist recovery")
    exercise = modes.add_parser("fuzz", help="replay shuffled scans with a physical position oracle")
    exercise.add_argument("--rounds", type=int, default=40)
    exercise.add_argument("--seed", type=int, default=1341)
    speed = modes.add_parser("bench", help="time a full local station replay")
    speed.add_argument("--rounds", type=int, default=8)
    speed.add_argument("--tiles", type=int, default=16)
    serve = modes.add_parser("serve")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=int(os.environ.get("APP_PORT", "19440")))
    request = modes.add_parser("request")
    request.add_argument("method", choices=("GET", "POST"))
    request.add_argument("path")
    body = request.add_mutually_exclusive_group()
    body.add_argument("--json")
    body.add_argument("--file", type=Path)
    export = modes.add_parser("export", help="export original cassette bytes")
    export.add_argument("case")
    export.add_argument("serial")
    export.add_argument("output", type=Path)
    reader = modes.add_parser("device-read", help="read a portable frame without the originating shelf")
    reader.add_argument("desk")
    reader.add_argument("frame", type=Path)
    return parser.parse_args(argv)


def run(options):
    match options.command:
        case "fuzz":
            return fuzz(exact_int(options.rounds, 1, 10000, "rounds"), options.seed)
        case "bench":
            rounds = exact_int(options.rounds, 1, 200, "rounds")
            tiles = exact_int(options.tiles, 1, 64, "tiles")
            return bench(rounds, Station, tiles)
        case "demo":
            return demo(options.root, Station)
        case "request":
            if options.file is not None:
                data = options.file.read_bytes()
            else:
                data = options.json
            return Station(options.root).request(options.method, options.path, parse_document(data))
        case "export":
            raw = Station(options.root).shelf.frame(options.case, options.serial)
            return copy_frame(raw, options.output)
        case "device-read":
            return mount_file(options.frame, options.desk)
        case "serve":
            with DeskServer((options.host, options.port), Station(options.root)) as server:
                try:
                    server.serve_forever()
                except KeyboardInterrupt:
                    pass
            return None


def main(argv=None):
    options = arguments(argv)
    try:
        result = run(options)
    except CardFault as error:
        print(json.dumps(error.as_dict(), ensure_ascii=False), file=sys.stderr)
        return 2
    except OSError as error:
        print(json.dumps({"error": "file-error", "detail": str(error)}, ensure_ascii=False), file=sys.stderr)
        return 2
    if result is not None:
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
