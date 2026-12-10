import unittest

from sandcard.alphabet.service import canonical_words, dense_book, dense_lengths, interpret, wire_word
from sandcard.inventory.contracts import CardFault


class TestDensePlanning(unittest.TestCase):
    def test_ridge_frequencies_minimize_actual_useful_bits(self):
        lengths = dense_lengths({"a": 8, "b": 4, "c": 2, "d": 1, "e": 1})
        self.assertEqual(lengths, {"a": 1, "b": 3, "c": 3, "d": 3, "e": 3})
        # The cheaper-looking 2-bit split is not a prefix tree for five classes.
        with self.assertRaises(CardFault):
            canonical_words({"a": 1, "b": 2, "c": 2, "d": 2, "e": 2})

    def test_zero_frequency_classes_are_not_encoded(self):
        lengths = dense_lengths({"a": 3, "b": 0, "c": 1, "d": 0, "e": 0})
        self.assertEqual(set(lengths), {"a", "c"})
        self.assertEqual(dense_lengths({"a": 3, "c": 1}), {"a": 1, "c": 1})
        self.assertEqual(dense_lengths({"a": 1, "b": 1, "c": 1, "d": 1, "e": 1}),
                         {"a": 2, "b": 2, "c": 2, "d": 3, "e": 3})

    def test_tie_breaks_on_widths_then_legend_keys(self):
        lengths = dense_lengths({"a": 1, "b": 1})
        self.assertEqual(lengths, {"a": 1, "b": 1})
        book = dense_book("PL-4", {"a": 1, "b": 1})
        self.assertEqual(dict(book.words), {"a": "0", "b": "1"})

    def test_dense_book_round_trips_through_wire_words(self):
        book = dense_book("PL-4", {"a": 8, "b": 4, "c": 2, "d": 1, "e": 1})
        self.assertEqual(dict(book.words), {"a": "0", "b": "100", "c": "101", "d": "110", "e": "111"})
        stream = "".join(wire_word(book, label) for label in "abcde")
        self.assertEqual(stream, "0100101110111")
        self.assertEqual(tuple(interpret(book, stream)), tuple("abcde"))

    def test_dense_planning_requires_an_observed_class(self):
        with self.assertRaisesRegex(CardFault, "at least one observed class"):
            dense_lengths({"a": 0, "b": 0})
