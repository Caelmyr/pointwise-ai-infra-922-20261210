from dataclasses import replace
import unittest

from sandcard.exercises import raw_example
from sandcard.exposure.contracts import Mark
from sandcard.exposure.service import check_marks, group_inventory, inspect, normalize_upload, parse_exposure, positions
from sandcard.inventory.contracts import CardFault
from sandcard.inventory.service import parse_manifest


class TestExposure(unittest.TestCase):
    def setUp(self):
        document, scans = raw_example("bench")
        self.manifest = parse_manifest(document)
        self.scan = scans[0]

    def test_masked_value_is_ignored_before_class_parsing(self):
        original = parse_exposure(self.manifest, self.scan)
        self.scan["rows"][3]["label"] = {"glare": [1, False, None]}
        changed = parse_exposure(self.manifest, self.scan)
        self.assertEqual(original, changed)
        self.assertEqual([position.offset for position, _ in positions(changed)], [0, 1, 2, 4])

    def test_scan_order_and_exact_replays_do_not_change_identity(self):
        reversed_scan = {**self.scan, "rows": list(reversed(self.scan["rows"]))}
        accepted = normalize_upload(self.manifest, [self.scan, reversed_scan])
        self.assertEqual(len(accepted), 1)
        self.assertEqual([mark.offset for mark in accepted[0].marks], list(range(5)))

    def test_replayed_tile_with_other_label_is_conflict(self):
        changed = {**self.scan, "rows": [{**self.scan["rows"][0], "label": "b"}, *self.scan["rows"][1:]]}
        with self.assertRaisesRegex(CardFault, "changes tile"):
            normalize_upload(self.manifest, [self.scan, changed])

    def test_duplicate_position_is_not_a_complete_scan(self):
        self.scan["rows"][-1]["offset"] = 1
        with self.assertRaisesRegex(CardFault, "occurs twice"):
            parse_exposure(self.manifest, self.scan)

    def test_complete_masked_scan_differs_from_unreported_scan(self):
        self.scan["rows"] = [{"offset": i, "valid": False} for i in range(5)]
        evidence = parse_exposure(self.manifest, self.scan)
        self.assertEqual(inspect(self.manifest, "upper", evidence)["mask_ranges"], [[0, 5]])
        self.assertEqual(inspect(self.manifest, "upper", None)["unreported"], 5)
        self.assertEqual(group_inventory([evidence])["blank"], ["upper"])

    def test_raw_mask_with_integer_flag_is_rejected(self):
        self.scan["rows"][3]["valid"] = 0
        with self.assertRaisesRegex(CardFault, "boolean"):
            parse_exposure(self.manifest, self.scan)

    def test_normalized_position_cannot_skip_or_repeat_an_offset(self):
        evidence = parse_exposure(self.manifest, self.scan)
        altered = replace(evidence, marks=(Mark(1, "a"), *evidence.marks[1:]))
        with self.assertRaisesRegex(CardFault, "invalid offset"):
            check_marks(self.manifest, altered)
