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

Start a local station with `python3 -m sandcard --root ./var/witness serve --port 19440`. `/routes` lists the matching JSON endpoints. `/healthz` reports station availability. See [the specification](docs/SPEC.md) and [the data flow](docs/DESIGN.md).

## Optional Docker Compose

```sh
docker compose up --build
```

The single `app` service listens on `127.0.0.1:19440` and keeps the shelf under `./var/compose`.
