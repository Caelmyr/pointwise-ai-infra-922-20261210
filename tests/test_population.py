from dataclasses import replace
import unittest

from sample_shop import sample
from sandcard.alphabet.service import fixed_book, widths
from sandcard.exposure.contracts import Mark
from sandcard.inventory.contracts import CardFault
from sandcard.population.service import census, check_archive, evidence_report, length_projection, ready, reconcile_counts, verify_marginal


class TestCensus(unittest.TestCase):
    def test_shards_replays_and_permutations_keep_integer_census(self):
        manifest, samples = sample("ridge")
        plain = census(manifest, [samples])
        other = census(manifest, ([samples[1]], [samples[0], samples[2]], [samples[0]]))
        self.assertEqual(plain, other)
        self.assertEqual(dict(other.counts), {"a": 8, "b": 4, "c": 2, "d": 1, "e": 1})
        self.assertEqual(other.total, 16)
        self.assertEqual(other.physical_order[0].tile, "west-field")

    def test_one_tile_tail_remains_unreported_until_observed(self):
        manifest, samples = sample("ridge")
        incomplete = census(manifest, (samples[:-1],))
        self.assertEqual(incomplete.absent, ("west-field",))
        with self.assertRaisesRegex(CardFault, "west-field"):
            ready(incomplete)
        full = census(manifest, (samples[:-1], samples[-1:]))
        self.assertNotEqual(full.evidence_sha256, incomplete.evidence_sha256)
        self.assertEqual(full.masked, 2)

    def test_mask_only_contributes_no_samples(self):
        manifest, samples = sample()
        masked = tuple(replace(row, marks=tuple(Mark(i, None) for i in range(len(row.marks)))) for row in samples)
        batch = census(manifest, (masked,))
        self.assertEqual((batch.complete, batch.total, batch.masked), (True, 0, 10))
        self.assertIsNone(evidence_report(batch)["source"]["first"])
        with self.assertRaisesRegex(CardFault, "all positions"):
            ready(batch)

    def test_marginal_match_cannot_rescue_out_of_order_pick(self):
        manifest, scans = sample()
        batch = census(manifest, (scans,))
        self.assertEqual(verify_marginal(batch, dict(batch.counts)), dict.fromkeys("abcde", 0))
        with self.assertRaisesRegex(CardFault, "physical order"):
            reconcile_counts(batch, reversed(batch.tokens))

    def test_legacy_projection_explains_missing_rare_class(self):
        manifest, scans = sample("ridge")
        proxy = length_projection(census(manifest, (scans,)), widths(fixed_book("PL-4")), 5)
        self.assertEqual(proxy["uncovered"], ["e"])
        self.assertIsNone(proxy["payload_bytes"])
        self.assertFalse(proxy["fits"])

    def test_archive_has_independent_membership_gate(self):
        manifest, scans = sample()
        batch = census(manifest, (scans,))
        with self.assertRaisesRegex(CardFault, "another frozen physical view"):
            check_archive(batch, inventory_id=batch.inventory_sha256, evidence_id="0" * 64,
                          legend=batch.legend, actual=batch.observations)
        with self.assertRaisesRegex(CardFault, "positions and classifications"):
            check_archive(batch, inventory_id=batch.inventory_sha256, evidence_id=batch.evidence_sha256,
                          legend=batch.legend, actual=list(reversed(batch.observations)))

    def test_class_witness_span_follows_manifest_order(self):
        manifest, scans = sample()
        detail = evidence_report(census(manifest, (scans,)))
        self.assertEqual(detail["source"]["labels"][0], {
            "label": "a", "count": 3,
            "first": {"tile": "upper", "offset": 0}, "last": {"tile": "lower", "offset": 2},
        })
