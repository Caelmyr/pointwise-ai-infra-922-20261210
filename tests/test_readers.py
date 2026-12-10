from dataclasses import replace
import unittest

from sample_shop import sample, standard_tape
from sandcard.alphabet.contracts import COMPATIBLE, DENSE
from sandcard.alphabet.service import fixed_book, parse_book
from sandcard.cassette.service import build, dump
from sandcard.inventory.contracts import CardFault
from sandcard.population.service import census, sequence_identity
from sandcard.readers.service import consume_frame, counter_check, reader_status


class TestReader(unittest.TestCase):
    def test_store_reader_sorts_physical_parts_to_drawers(self):
        result = consume_frame(dump(standard_tape()), "store-four")
        self.assertEqual(result["drawers"], {"amber": 2, "clear": 3, "dark": 1, "double": 0, "pale": 2})
        self.assertEqual(result["items"][3], {"tile": "upper", "offset": 4, "label": "a", "drawer": "clear", "from_bit": 6, "until_bit": 8})
        self.assertEqual([row["drawer"] for row in result["rack"]], ["amber", "clear", "dark", "pale"])

    def test_mobile_reader_checks_physical_slot_before_pick(self):
        manifest, scans = sample("ridge")
        frame = build(census(manifest, (scans,)), "ridge", fixed_book("PL-4", COMPATIBLE))
        self.assertEqual(len(frame.payload), 5)
        self.assertTrue(reader_status(frame)["store-four"]["mountable"])
        with self.assertRaisesRegex(CardFault, "fits 4 payload bytes"):
            consume_frame(dump(frame), "mobile")

    def test_store_reader_rejects_configuration_it_cannot_load(self):
        manifest, scans = sample()
        book = parse_book({"format": DENSE, "legend": "PL-4", "words": {"a": "00", "b": "01", "c": "10", "d": "11"}})
        tape = build(census(manifest, (scans,)), "native", book)
        self.assertEqual(len(consume_frame(dump(tape), "mobile")["items"]), 8)
        with self.assertRaisesRegex(CardFault, "cannot load"):
            consume_frame(dump(tape), "store-four")

    def test_independent_portable_reader_rejects_backwards_positions(self):
        tape = standard_tape()
        physical_order = (tape.locations[1], tape.locations[0], *tape.locations[2:])
        digest = sequence_identity(zip(physical_order, "acbadabd"))
        forged = replace(tape, locations=physical_order, sequence_sha256=digest)
        with self.assertRaisesRegex(CardFault, "run backwards"):
            consume_frame(dump(forged), "store-four")

    def test_partial_drawer_inventory_is_not_a_verifiable_check(self):
        result = consume_frame(dump(standard_tape()), "store-four")
        with self.assertRaisesRegex(CardFault, "every installed drawer"):
            counter_check(result, {"clear": 3})

    def test_drawer_check_counts_what_was_actually_loaded(self):
        result = consume_frame(dump(standard_tape()), "mobile")
        self.assertTrue(counter_check(result, result["drawers"])["matches"])
        checked = counter_check(result, {**result["drawers"], "clear": 2})
        self.assertEqual(checked["differences"], [{"drawer": "clear", "loaded": 2, "picked": 3}])

    def test_one_new_label_is_not_lost_in_old_reader_escape(self):
        manifest, scans = sample("ridge")
        tape = build(census(manifest, (scans,)), "ridge", fixed_book("PL-4", COMPATIBLE))
        result = consume_frame(dump(tape), "store-four")
        self.assertEqual(result["drawers"]["double"], 1)
        self.assertEqual(next(item for item in result["items"] if item["label"] == "e")["offset"], 4)

    def test_wire_spans_measure_extended_escape_without_exposing_fill_bits(self):
        manifest, scans = sample("ridge")
        tape = build(census(manifest, (scans,)), "ridge", fixed_book("PL-4", COMPATIBLE))
        result = consume_frame(dump(tape), "store-four")
        spans = [(row["label"], row["from_bit"], row["until_bit"]) for row in result["items"]]
        self.assertEqual(spans[0][1], 0)
        self.assertEqual(spans[-1][2], 38)
        self.assertTrue(all(item[2] == following[1] for item, following in zip(spans, spans[1:])))
        self.assertEqual({label: width - start for label, start, width in spans}, {"a": 2, "b": 2, "c": 2, "d": 5, "e": 5})
