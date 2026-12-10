import unittest

from sandcard.alphabet.contracts import COMPATIBLE, DENSE
from sandcard.alphabet.service import book_budget, canonical_words, covered_legend, fixed_book, interpret, parse_book, wire_word
from sandcard.inventory.contracts import CardFault


class TestAlphabet(unittest.TestCase):
    def test_installed_fixed_book_round_trips(self):
        book = fixed_book("PL-4")
        data = "".join(wire_word(book, char) for char in "dabcd")
        self.assertEqual(data, "1100011011")
        self.assertEqual(tuple(interpret(book, data)), tuple("dabcd"))

    def test_reject_existing_word_as_prefix(self):
        with self.assertRaisesRegex(CardFault, "colliding"):
            parse_book({"format": DENSE, "legend": "PL-4", "words": {"a": "0", "b": "01"}})

    def test_kraft_budget_rejects_overcommitted_tree(self):
        with self.assertRaisesRegex(CardFault, "exceed available"):
            canonical_words({"a": 1, "b": 1, "c": 3})
        self.assertEqual(canonical_words({"b": 2, "a": 1, "c": 2}), {"a": "0", "b": "10", "c": "11"})

    def test_dense_reader_refuses_noncanonical_prefix_assignment(self):
        with self.assertRaisesRegex(CardFault, "declared widths"):
            parse_book({"format": DENSE, "legend": "PL-4", "words": {"a": "1", "b": "00"}})

    def test_escape_is_exact_three_bit_legend_index(self):
        book = fixed_book("PL-4", COMPATIBLE)
        self.assertEqual(wire_word(book, "e"), "11100")
        self.assertEqual(tuple(interpret(book, "11100")), ("e",))
        self.assertEqual(covered_legend(book)[-1]["effective_width"], 5)
        self.assertEqual(book_budget(book)["occupied"], 4)

    def test_reader_distinguishes_missing_bits_and_bad_escape_index(self):
        book = fixed_book("PL-4", COMPATIBLE)
        for bits, code in [("1110", "broken-escape"), ("11111", "bad-escape-index"), ("11000", "bad-escape-index")]:
            with self.subTest(bits=bits), self.assertRaises(CardFault) as error:
                tuple(interpret(book, bits))
            self.assertEqual(error.exception.code, code)

    def test_sparse_book_cannot_silently_read_unallocated_leaf(self):
        book = parse_book({"format": DENSE, "legend": "PL-4", "words": {"c": "0"}})
        self.assertEqual(book_budget(book)["free"], 4)
        with self.assertRaisesRegex(CardFault, "no complete prefix"):
            tuple(interpret(book, "01"))
