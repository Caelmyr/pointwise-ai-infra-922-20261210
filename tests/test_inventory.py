import unittest

from sandcard.exercises import raw_example
from sandcard.inventory.contracts import CardFault, LIBRARY
from sandcard.inventory.service import component, fingerprint, manifest_change, parse_manifest, report


class TestManifest(unittest.TestCase):
    def setUp(self):
        self.document = raw_example("bench")[0]

    def test_physical_order_is_frozen_into_identity(self):
        manifest = parse_manifest(self.document)
        other = parse_manifest({**self.document, "tiles": list(reversed(self.document["tiles"]))})
        self.assertEqual(manifest.tiles[0].name, "upper")
        self.assertNotEqual(report(other)["inventory_sha256"], report(manifest)["inventory_sha256"])
        self.assertEqual(manifest_change(manifest, other), ["changed pickup order"])

    def test_object_key_order_does_not_change_digest(self):
        manifest = parse_manifest(self.document)
        self.assertEqual(fingerprint(dict(reversed(list(self.document.items())))), fingerprint(manifest.as_dict()))
        self.assertEqual(parse_manifest(manifest.as_dict()), manifest)

    def test_reject_duplicate_tile(self):
        self.document["tiles"].append(self.document["tiles"][0])
        with self.assertRaisesRegex(CardFault, "occurs twice"):
            parse_manifest(self.document)

    def test_does_not_accept_boolean_slot_count(self):
        self.document["tiles"][0]["slots"] = True
        with self.assertRaisesRegex(CardFault, "integer"):
            parse_manifest(self.document)

    def test_case_and_tile_names_are_shelf_components(self):
        for name in ["..", "a/b", "/abs", "%2f", "Upper", "", "1" * 33, None]:
            with self.subTest(name=name), self.assertRaises(CardFault):
                component(name, "case")
        self.assertEqual(component("a-01", "case"), "a-01")

    def test_unknown_and_unhashable_legend_values_are_rejected(self):
        for revision in ("NEW", ["PL-4"], 4):
            with self.subTest(revision=revision), self.assertRaisesRegex(CardFault, "legend"):
                parse_manifest({**self.document, "legend": revision})
        self.assertEqual(LIBRARY["PL-4"].numbered(4).drawer, "double")
        self.assertIsNone(LIBRARY["PL-4"].numbered(5))

    def test_inventory_total_has_bound_independent_of_per_tile_bound(self):
        self.document["tiles"][0]["slots"] = 4096
        with self.assertRaisesRegex(CardFault, "positions"):
            parse_manifest(self.document)
        report_data = report(parse_manifest({**self.document, "tiles": self.document["tiles"][:1]}))
        self.assertEqual(report_data["positions"], 4096)
