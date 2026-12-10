from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from sample_shop import set_up_shelf
from sandcard.alphabet.contracts import COMPATIBLE, DENSE
from sandcard.inventory.contracts import CardFault
from sandcard.readers.service import consume_frame
from sandcard.station import Station


RIDGE_COUNTS = {"a": 8, "b": 4, "c": 2, "d": 1, "e": 1}
EXPECTED_DRAWERS = {"amber": 4, "clear": 8, "dark": 2, "double": 1, "pale": 1}


class TestRidgeBoxFlow(unittest.TestCase):
    def setUp(self):
        self.tmp = self.enterContext(TemporaryDirectory())
        self.station = set_up_shelf(self.tmp, "ridge")

    def test_default_stamp_still_rejects_the_fifth_class(self):
        with self.assertRaisesRegex(CardFault, "represent e"):
            self.station.request("POST", "/stamp/ridge/plain", {})
        with self.assertRaisesRegex(CardFault, "no sealed tape"):
            self.station.request("GET", "/box/ridge/plain")

    def test_planner_reports_box_type_bits_and_compatible_readers(self):
        plans = self.station.request("GET", "/box-plans/ridge")
        by_format = {plan["format"]: plan for plan in plans["plans"]}
        self.assertFalse(by_format["museum-direct"]["feasible"])
        escape = by_format["museum-escape"]
        dense = by_format["cabinet-dense"]
        self.assertTrue(escape["feasible"] and dense["feasible"])
        self.assertEqual((escape["useful_bits"], escape["payload_bytes"]), (38, 5))
        self.assertEqual(escape["compatible_desks"], ["store-four"])
        self.assertEqual((dense["useful_bits"], dense["payload_bytes"]), (32, 4))
        self.assertEqual(dense["words"], {"a": "0", "b": "100", "c": "101", "d": "110", "e": "111"})
        self.assertEqual(dense["compatible_desks"], ["mobile"])
        self.assertEqual(plans["minimum_useful_bits_format"], DENSE)
        self.assertEqual(plans["masked"], 2)

    def test_escape_box_round_trips_on_wired_reader_only(self):
        stamped = self.station.request("POST", "/stamp/ridge/esc", {"format": COMPATIBLE})
        self.assertEqual((stamped["format"], stamped["payload_bytes"], stamped["positions"]),
                         (COMPATIBLE, 5, 16))
        picks = self.station.request("POST", "/pull/ridge/esc/store-four", {})
        self.assertEqual(picks["drawers"], EXPECTED_DRAWERS)
        self.assertEqual(picks["items"][0], {
            "drawer": "clear", "from_bit": 0, "label": "a", "offset": 0,
            "tile": "west-field", "until_bit": 2})
        with self.assertRaisesRegex(CardFault, "fits 4 payload bytes"):
            self.station.request("POST", "/pull/ridge/esc/mobile", {})
        with self.assertRaisesRegex(CardFault, "no picklist"):
            self.station.request("GET", "/picklist/ridge/esc/mobile")

    def test_dense_box_round_trips_on_mobile_reader_only(self):
        stamped = self.station.request("POST", "/stamp/ridge/dns", {"format": DENSE})
        self.assertEqual((stamped["format"], stamped["useful_bits"], stamped["payload_bytes"]),
                         (DENSE, 32, 4))
        picks = self.station.request("POST", "/pull/ridge/dns/mobile", {})
        self.assertEqual(picks["drawers"], EXPECTED_DRAWERS)
        with self.assertRaisesRegex(CardFault, "cannot load cabinet-dense"):
            self.station.request("POST", "/pull/ridge/dns/store-four", {})
        with self.assertRaisesRegex(CardFault, "no picklist"):
            self.station.request("GET", "/picklist/ridge/dns/store-four")

    def test_reopened_ledger_keeps_frames_and_both_receipts(self):
        self.station.request("POST", "/stamp/ridge/esc", {"format": COMPATIBLE})
        self.station.request("POST", "/stamp/ridge/dns", {"format": DENSE})
        first = self.station.request("POST", "/pull/ridge/esc/store-four", {})
        second = self.station.request("POST", "/pull/ridge/dns/mobile", {})
        reopened = Station(self.tmp)
        self.assertEqual(reopened.request("GET", "/picklist/ridge/esc/store-four")["items"], first["items"])
        self.assertEqual(reopened.request("GET", "/picklist/ridge/dns/mobile")["items"], second["items"])
        box = reopened.request("GET", "/box/ridge/dns")
        self.assertEqual(box["format"], DENSE)
        self.assertEqual(box["storage"]["fill_bits"], 0)
        self.assertFalse(box["devices"]["store-four"].get("mountable", False))

    def test_exported_frame_is_independently_readable_by_its_reader(self):
        self.station.request("POST", "/stamp/ridge/dns", {"format": DENSE})
        output = Path(self.tmp) / "ridge-dense.card"
        from sandcard.cassette.service import copy_frame
        raw = self.station.shelf.frame("ridge", "dns")
        copy_frame(raw, output)
        result = consume_frame(output.read_bytes(), "mobile")
        self.assertEqual(len(result["items"]), 16)
        self.assertEqual(result["drawers"], EXPECTED_DRAWERS)

    def test_unknown_format_and_bad_fields_are_diagnosed(self):
        with self.assertRaisesRegex(CardFault, "choose one of"):
            self.station.request("POST", "/stamp/ridge/x", {"format": "mystery"})
        with self.assertRaisesRegex(CardFault, "unexpected"):
            self.station.request("POST", "/stamp/ridge/x", {"format": DENSE, "extra": 1})

    def test_shuffled_split_and_resend_intake_seals_identical_boxes(self):
        from sandcard.exercises import raw_example
        _, scans = raw_example("ridge")
        shuffled = [dict(scan, rows=list(reversed(scan["rows"]))) for scan in reversed(scans)]
        other_root = self.enterContext(TemporaryDirectory())
        other = Station(other_root)
        manifest, _ = raw_example("ridge")
        other.request("POST", "/manifest", manifest)
        other.request("POST", "/scan/ridge", {"scans": shuffled[1:]})
        # Exact resend of the first tile contributes no extra weight.
        other.request("POST", "/scan/ridge", {"scans": [shuffled[0], shuffled[0]]})
        counts = other.request("GET", "/counts/ridge")
        self.assertEqual(counts["counts"], RIDGE_COUNTS)
        self.assertEqual(counts["masked"], 2)
        box = other.request("POST", "/stamp/ridge/esc", {"format": COMPATIBLE})
        reference = self.station.request("POST", "/stamp/ridge/esc", {"format": COMPATIBLE})
        self.assertEqual(box["payload_hex"], reference["payload_hex"])
        self.assertEqual(box["evidence_sha256"], counts["evidence_sha256"])
