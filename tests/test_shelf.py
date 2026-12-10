from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest

from sample_shop import set_up_shelf, standard_tape
from sandcard.cassette.service import dump
from sandcard.exercises import raw_example
from sandcard.inventory.contracts import CardFault
from sandcard.readers.service import consume_frame
from sandcard.shelf.service import Shelf
from sandcard.station import Station


class TestShelf(unittest.TestCase):
    def setUp(self):
        self.tmp = self.enterContext(TemporaryDirectory())
        self.station = Station(self.tmp)
        self.document, self.scans = raw_example("bench")
        self.station.register(self.document)

    def test_idempotent_manifest_and_frozen_order(self):
        self.assertFalse(self.station.register(self.document)["stored"])
        with self.assertRaisesRegex(CardFault, "changed pickup order"):
            self.station.register({**self.document, "tiles": list(reversed(self.document["tiles"]))})
        self.assertEqual(self.station.shelf.manifest("bench").as_dict(), self.document)

    def test_conflicting_scan_rolls_back_sibling_from_same_upload(self):
        upper, lower = self.scans
        self.station.submit("bench", {"scans": [upper]})
        upper["rows"][0]["label"] = "b"
        with self.assertRaisesRegex(CardFault, "recorded positions"):
            self.station.submit("bench", {"scans": [lower, upper]})
        self.assertEqual(self.station.shelf.snapshot("bench").absent, ("lower",))

    def test_competing_observations_leave_a_single_tile_witness(self):
        original = self.scans[0]
        rival = {**original, "rows": [{**original["rows"][0], "label": "b"}, *original["rows"][1:]]}
        barrier = Barrier(2)

        def submit(raw):
            station = Station(self.tmp)
            barrier.wait(timeout=3)
            try:
                return station.submit("bench", {"scans": [raw]})["scans"][0]["stored"]
            except CardFault as error:
                return error.code

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(pool.map(submit, [original, rival]), [True, "tile-conflict"])
        self.assertEqual(Shelf(self.tmp).snapshot("bench").tiles_seen, 1)

    def test_cold_shelf_retrieves_original_frame_and_receipt(self):
        station = set_up_shelf(self.tmp)
        tape = standard_tape()
        self.assertTrue(station.shelf.record(tape))
        result = station.shelf.pick("bench", "ordinary", "store-four", consume_frame)
        reopened = Shelf(self.tmp)
        self.assertTrue(Path(self.tmp, "mounts.sqlite3").is_file())
        self.assertEqual(reopened.frame("bench", "ordinary"), dump(tape))
        self.assertEqual(reopened.picklist("bench", "ordinary", "store-four")["items"], result["items"])
        self.assertFalse(reopened.pick("bench", "ordinary", "store-four", consume_frame)["recorded"])

    def test_same_histogram_cannot_sign_against_wrong_evidence(self):
        station = set_up_shelf(self.tmp)
        tape = replace(standard_tape(), evidence_sha256="a" * 64)
        with self.assertRaisesRegex(CardFault, "another frozen physical view"):
            station.shelf.record(tape)
        with self.assertRaisesRegex(CardFault, "no sealed tape"):
            station.shelf.frame("bench", "ordinary")

    def test_concurrent_pulls_record_one_receipt_and_replay_identically(self):
        station = set_up_shelf(self.tmp)
        station.shelf.record(standard_tape())
        barrier = Barrier(2)

        def pull(_):
            shelf = Shelf(self.tmp)
            barrier.wait(timeout=3)
            return shelf.pick("bench", "ordinary", "store-four", consume_frame)

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(pull, range(2)))
        self.assertCountEqual([result["recorded"] for result in results], [True, False])
        self.assertEqual(results[0]["items"], results[1]["items"])

    def test_rejected_reader_does_not_create_picklist(self):
        station = set_up_shelf(self.tmp)
        station.shelf.record(standard_tape())
        with self.assertRaisesRegex(CardFault, "not installed"):
            station.shelf.pick("bench", "ordinary", "outdoors", consume_frame)
        with self.assertRaisesRegex(CardFault, "no picklist"):
            station.shelf.picklist("bench", "ordinary", "outdoors")

    def test_ledger_enforces_wal_and_foreign_key_links(self):
        with self.station.shelf.location.connection() as db:
            self.assertEqual(db.execute("PRAGMA journal_mode").fetchone(), ("wal",))
            self.assertEqual(db.execute("PRAGMA foreign_keys").fetchone(), (1,))
        with self.assertRaisesRegex(CardFault, "awaiting physical tiles"):
            self.station.shelf.record(standard_tape())
        with self.assertRaisesRegex(CardFault, "no sealed tape"):
            self.station.shelf.frame("bench", "ordinary")
