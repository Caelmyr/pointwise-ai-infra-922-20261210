# Polarizing sample card desk

## Local Python 3.11

Run from the project directory with the standard library.

```sh
export PYTHONPATH=src PYTHONDONTWRITEBYTECODE=1
python3 -m unittest discover -s tests -v
python3 -m sandcard --root ./var/museum demo
python3 -m sandcard fuzz --rounds 80 --seed 1341
python3 -m sandcard bench --rounds 8
```

## Register and retrieve a card

```sh
python3 -m sandcard --root ./var/witness request POST /manifest --file examples/bench-manifest.json
python3 -m sandcard --root ./var/witness request POST /scan/bench --file examples/bench-scan.json
python3 -m sandcard --root ./var/witness request GET /counts/bench
python3 -m sandcard --root ./var/witness request POST /stamp/bench/mount01
python3 -m sandcard --root ./var/witness request POST /pull/bench/mount01/store-four
python3 -m sandcard --root ./var/witness export bench mount01 mount01.card
python3 -m sandcard device-read mobile mount01.card
```

`export` copies the exact archived bytes. A destination can read the copy using only the destination program and file. Use `GET /picklist/bench/mount01/store-four` for the archived drawer assignments. A reopened station uses the same `--root` to recover its existing SQLite shelf. To inspect scanner coverage, use `GET /inspect/bench/upper`.

## Sign the five-class ridge mount

The `ridge` examples observe class `e`, which the fixed `museum-direct` table cannot encode. `GET /box-plans/ridge` prices the installed formats against the frozen census (16 observed positions, two covered). The escape box (`museum-escape`, 38 useful bits in five payload bytes) mounts on `store-four`; the dense box (`cabinet-dense`, 32 useful bits in four payload bytes) mounts on `mobile`. Each box keeps the frozen legend revision, evidence digest and physical position bindings; covered positions are never encoded.

```sh
python3 -m sandcard --root ./var/witness request POST /manifest --file examples/ridge-manifest.json
python3 -m sandcard --root ./var/witness request POST /scan/ridge --file examples/ridge-scan.json
python3 -m sandcard --root ./var/witness request GET /box-plans/ridge
python3 -m sandcard --root ./var/witness request POST /stamp/ridge/ridge-escape --json '{"format":"museum-escape"}'
python3 -m sandcard --root ./var/witness request POST /stamp/ridge/ridge-dense --json '{"format":"cabinet-dense"}'
python3 -m sandcard --root ./var/witness request POST /pull/ridge/ridge-escape/store-four
python3 -m sandcard --root ./var/witness request POST /pull/ridge/ridge-dense/mobile
python3 -m sandcard --root ./var/witness export ridge ridge-dense ridge-dense.card
python3 -m sandcard device-read mobile ridge-dense.card
```

A mismatched desk refuses the frame (slot capacity or installed format) and stores no picklist; `GET /picklist/...` for that desk then returns 404. `POST /stamp` with no `format` still seals `museum-direct`, so ordinary mounts keep their original bytes.

Start a local station with `python3 -m sandcard --root ./var/witness serve --port 19440`. `/routes` lists the matching JSON endpoints. `/healthz` reports station availability. See [the specification](docs/SPEC.md) and [the data flow](docs/DESIGN.md).

## Optional Docker Compose

```sh
docker compose up --build
```

The single `app` service listens on `127.0.0.1:19440` and keeps the shelf under `./var/compose`.
