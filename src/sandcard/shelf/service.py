"""Maintain frozen scans, issued tape bytes and independent desk receipts."""
import json
from pathlib import Path

from sandcard.cassette.service import dump, load, replay
from sandcard.exposure.service import inspect, parse_exposure, proof
from sandcard.inventory.contracts import CardFault
from sandcard.inventory.service import canonical, component, manifest_change, parse_manifest
from sandcard.population.service import census, check_archive, ready

from .contracts import ShelfLocation


def _manifest(db, case):
    row = db.execute("SELECT manifest FROM mount WHERE case_name=?", (case,)).fetchone()
    if row is None:
        raise CardFault("mount-missing", f"mount {case} is not registered")
    return parse_manifest(json.loads(row[0]))


def _exposures(db, manifest):
    rows = db.execute("SELECT evidence FROM exposure WHERE case_name=?", (manifest.case,))
    return tuple(parse_exposure(manifest, json.loads(evidence)) for evidence, in rows)


def _frame(db, case, serial):
    row = db.execute("SELECT frame FROM tape WHERE case_name=? AND serial=?", (case, serial)).fetchone()
    if row is None:
        raise CardFault("tape-missing", f"there is no sealed tape {case}/{serial}")
    return row[0]


class Shelf:
    def __init__(self, root):
        self.location = ShelfLocation(Path(root))
        self.location.prepare()

    def register(self, manifest):
        encoded = canonical(manifest.as_dict())
        with self.location.connection(write=True) as db:
            old = db.execute("SELECT manifest FROM mount WHERE case_name=?", (manifest.case,)).fetchone()
            if old is None:
                db.execute("INSERT INTO mount VALUES (?, ?)", (manifest.case, encoded))
                return True
            if old[0] != encoded:
                changes = manifest_change(parse_manifest(json.loads(old[0])), manifest)
                raise CardFault("mount-conflict", f"manifest {manifest.case} is already frozen: " + ", ".join(changes))
        return False

    def manifest(self, case):
        with self.location.connection() as db:
            return _manifest(db, component(case, "case"))

    def submit(self, case, exposures):
        component(case, "case")
        reports = []
        with self.location.connection(write=True) as db:
            manifest = _manifest(db, case)
            for exposure in exposures:
                valid = parse_exposure(manifest, exposure.as_dict())
                new = canonical(valid.as_dict())
                values = (case, valid.tile)
                row = db.execute("SELECT evidence FROM exposure WHERE case_name=? AND tile=?", values).fetchone()
                if row is not None and row[0] != new:
                    raise CardFault("tile-conflict", f"recorded positions of tile {valid.tile} disagree")
                if row is None:
                    db.execute("INSERT INTO exposure VALUES (?, ?, ?)", (*values, new))
                reports.append({**proof(valid), "stored": row is None})
        return reports

    def inspection(self, case, tile_name):
        with self.location.connection() as db:
            manifest = _manifest(db, component(case, "case"))
            values = (case, component(tile_name, "tile"))
            row = db.execute("SELECT evidence FROM exposure WHERE case_name=? AND tile=?", values).fetchone()
            evidence = None if row is None else parse_exposure(manifest, json.loads(row[0]))
            return inspect(manifest, tile_name, evidence)

    def snapshot(self, case):
        with self.location.connection() as db:
            manifest = _manifest(db, component(case, "case"))
            return census(manifest, (_exposures(db, manifest),))

    def record(self, tape):
        frame = dump(tape)
        checked = load(frame)
        decoded = replay(checked)
        with self.location.connection(write=True) as db:
            manifest = _manifest(db, tape.case)
            batch = ready(census(manifest, (_exposures(db, manifest),)))
            check_archive(
                batch, inventory_id=checked.inventory_sha256, evidence_id=checked.evidence_sha256,
                legend=checked.book.legend, actual=decoded,
            )
            old = db.execute("SELECT frame FROM tape WHERE case_name=? AND serial=?", (tape.case, tape.serial)).fetchone()
            if old is None:
                db.execute("INSERT INTO tape VALUES (?, ?, ?)", (tape.case, tape.serial, frame))
                return True
            if old[0] != frame:
                raise CardFault("serial-conflict", "the serial identifies different archived bytes")
        return False

    def frame(self, case, serial):
        keys = (component(case, "case"), component(serial, "serial"))
        with self.location.connection() as db:
            return _frame(db, *keys)

    def pick(self, case, serial, desk, consume_frame):
        keys = (component(case, "case"), component(serial, "serial"), component(desk, "desk"))
        # Immutable source bytes allow actual decoding outside the write lock.
        payload = consume_frame(self.frame(case, serial), desk)
        encoded = canonical(payload)
        with self.location.connection(write=True) as db:
            existing = db.execute("SELECT result FROM picklist WHERE case_name=? AND serial=? AND desk=?", keys).fetchone()
            if existing is None:
                db.execute("INSERT INTO picklist VALUES (?, ?, ?, ?)", (*keys, encoded))
            elif existing[0] != encoded:
                raise CardFault("pick-conflict", "the desk's retained result differs from this decoding")
        return {**payload, "recorded": existing is None}

    def picklist(self, case, serial, desk):
        keys = (component(case, "case"), component(serial, "serial"), component(desk, "desk"))
        with self.location.connection() as db:
            found = db.execute("SELECT result FROM picklist WHERE case_name=? AND serial=? AND desk=?", keys).fetchone()
        if found is None:
            raise CardFault("picklist-missing", "this desk has issued no picklist for that tape")
        return json.loads(found[0])
