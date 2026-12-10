from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from sample_shop import sample, standard_tape
from sandcard.alphabet.service import fixed_book
from sandcard.cassette.service import build, copy_frame, dump, load, portable_frame, replay, space
from sandcard.inventory.contracts import CardFault
from sandcard.population.service import census


class TestCassette(unittest.TestCase):
    def test_baseline_raw_cassette_has_frozen_source_and_wire_bytes(self):
        original = standard_tape()
        reopened = load(dump(original))
        self.assertEqual(original, reopened)
        self.assertEqual(reopened.payload.hex(), "24c7")
        self.assertEqual(reopened.useful_bits, 16)
        self.assertEqual(reopened.summary()["positions"], 8)

    def test_checksum_catches_raw_byte_flip(self):
        raw = bytearray(dump(standard_tape()))
        raw[-33] ^= 1
        with self.assertRaisesRegex(CardFault, "sealed frame"):
            load(bytes(raw))

    def test_real_zero_ending_is_not_byte_fill(self):
        manifest, scans = sample()
        sample_batch = census(manifest, (scans,))
        first = replace(sample_batch, observations=sample_batch.observations[:1],
                        counts=(("a", 1), ("b", 0), ("c", 0), ("d", 0), ("e", 0)))
        tape = load(dump(build(first, "single", fixed_book("PL-4"))))
        self.assertEqual((tape.payload, tape.useful_bits), (b"\x00", 2))
        self.assertEqual(replay(tape), first.observations)
        self.assertEqual(space(tape)["fill_bits"], 6)

    def test_nonzero_fill_is_illegal_even_with_container_checksum(self):
        original = standard_tape()
        changed = replace(original, useful_bits=15)
        with self.assertRaisesRegex(CardFault, "nonzero byte fill"):
            load(dump(changed))

    def test_stale_sequence_fingerprint_is_rejected_after_decoding(self):
        original = standard_tape()
        changed = load(dump(replace(original, payload=b"\x00\x00")))
        with self.assertRaisesRegex(CardFault, "differs from the frozen pick sequence"):
            replay(changed)

    def test_new_class_is_current_uncovered_boundary(self):
        manifest, scans = sample("ridge")
        with self.assertRaisesRegex(CardFault, "represent e"):
            build(census(manifest, (scans,)), "ridge", fixed_book("PL-4"))

    def test_exported_file_preserves_exact_frame_and_refuses_overwrite(self):
        payload = dump(standard_tape())
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "box.card"
            result = copy_frame(payload, path)
            self.assertEqual(portable_frame(path), payload)
            self.assertEqual(result["payload_bytes"], 2)
            with self.assertRaises(FileExistsError):
                copy_frame(payload, path)

    def test_portable_frame_does_not_replace_existing_valid_file(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "witness.card"
            original = dump(standard_tape())
            copy_frame(original, path)
            corrected = dump(replace(standard_tape(), serial="another"))
            with self.assertRaises(FileExistsError):
                copy_frame(corrected, path)
            self.assertEqual(sorted(Path(tmp).iterdir()), [path])
            self.assertEqual(path.read_bytes(), original)

    def test_export_validates_checksum_before_creating_output(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "broken.card"
            data = dump(standard_tape())
            with self.assertRaisesRegex(CardFault, "sealed frame"):
                copy_frame(data[:-1] + bytes([data[-1] ^ 1]), path)
            self.assertEqual(list(Path(tmp).iterdir()), [])
