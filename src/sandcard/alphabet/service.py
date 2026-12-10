"""Read and write finite prefix words with bounded hardware tables."""
from itertools import combinations_with_replacement

from sandcard.inventory.contracts import CardFault, LIBRARY
from sandcard.inventory.service import dictionary, exact_fields

from .contracts import CodeBook, DIALECTS, DENSE, ESCAPE, STANDARD


def canonical_words(lengths):
    """Canonical positive-width words, in length and then legend-key order."""
    code = 0
    previous = 0
    words = {}
    for label, width in sorted(lengths.items(), key=lambda pair: (pair[1], pair[0])):
        if type(width) is not int or not 1 <= width <= 3:
            raise CardFault("code-width", "a cabinet code must be one to three bits")
        code <<= width - previous
        if code >= (1 << width):
            raise CardFault("prefix-capacity", "code lengths exceed available prefix slots")
        words[label] = f"{code:0{width}b}"
        code += 1
        previous = width
    return words


def dense_lengths(frequencies):
    """Choose canonical cabinet-dense lengths minimizing total useful bits.

    Only classes with a positive observed frequency need words. Every
    one-to-three-bit length assignment whose canonical tree fits the three-bit
    prefix slots is priced with the box's actual integer frequencies, then the
    cheapest (and on ties the narrowest, lexicographically smallest) one wins.
    """
    active = sorted(label for label, weight in frequencies.items() if weight)
    if not active:
        raise CardFault("no-labels", "a cabinet-dense box requires at least one observed class")
    candidates = []
    for widths in combinations_with_replacement(range(1, 4), len(active)):
        lengths = dict(zip(active, widths))
        try:
            canonical_words(dict(lengths))
        except CardFault:
            continue
        cost = sum(frequencies[label] * lengths[label] for label in active)
        candidates.append((cost, tuple(lengths[label] for label in active), lengths))
    if not candidates:
        raise CardFault("prefix-capacity", "the observed classes exceed the three-bit cabinet table")
    return min(candidates, key=lambda option: (option[0], option[1]))[2]


def dense_book(revision, frequencies):
    """Build the canonical cabinet-dense table for the observed frequencies."""
    lengths = dense_lengths(frequencies)
    return parse_book({"format": DENSE, "legend": revision, "words": canonical_words(lengths)})


def parse_book(document):
    exact_fields(document, ("format", "legend", "words"), "codebook")
    dialect_name, revision = document["format"], document["legend"]
    if not isinstance(dialect_name, str) or dialect_name not in DIALECTS:
        raise CardFault("unknown-format", "this tape format is not installed")
    if not isinstance(revision, str) or revision not in LIBRARY:
        raise CardFault("unknown-legend", "the codebook's legend is not installed")
    dialect = DIALECTS[dialect_name]
    words = dictionary(document["words"], "code words")
    if not 1 <= len(words) <= (1 << dialect.width):
        raise CardFault("prefix-capacity", "the book has an invalid number of entries")
    for label, word in words.items():
        if LIBRARY[revision].named(label) is None and not (label == ESCAPE and dialect.escape_width):
            raise CardFault("unknown-class", f"codebook label {label} is unavailable")
        if not isinstance(word, str) or not 1 <= len(word) <= dialect.width or set(word) - {"0", "1"}:
            raise CardFault("code-width", f"invalid codeword for {label}")
    seen = set()
    for word in sorted(words.values(), key=len):
        if any(word[:n] in seen for n in range(1, len(word) + 1)):
            raise CardFault("prefix-collision", "the book has colliding wire prefixes")
        seen.add(word)
    if dialect.table is not None and words != dict(dialect.table):
        raise CardFault("wrong-fixed-book", "fixed format requires the installed reader table")
    if dialect.table is None and words != canonical_words({label: len(word) for label, word in words.items()}):
        raise CardFault("noncanonical-book", "cabinet words do not match the declared widths")
    return CodeBook(dialect, revision, tuple(sorted(words.items())))


def fixed_book(revision, format_name=STANDARD):
    dialect = DIALECTS.get(format_name)
    if dialect is None or dialect.table is None:
        raise CardFault("not-fixed", "that format requires lengths rather than the installed table")
    return parse_book({"format": dialect.name, "legend": revision, "words": dict(dialect.table)})


def widths(book):
    legend = LIBRARY[book.legend]
    direct = {label: len(word) for label, word in book.words if label != ESCAPE}
    escape = book.word(ESCAPE)
    if escape is not None:
        for item in legend.classes:
            direct.setdefault(item.key, len(escape) + book.dialect.escape_width)
    return direct


def wire_word(book, label):
    direct = book.word(label)
    if direct is not None and label != ESCAPE:
        return direct
    escape = book.word(ESCAPE)
    entry = LIBRARY[book.legend].named(label)
    if escape is None or entry is None:
        raise CardFault("uncovered-class", f"label {label} is unavailable in the selected format")
    return escape + f"{entry.index:0{book.dialect.escape_width}b}"


def scan_words(book, bit_text):
    """Return each decoded label with its half-open interval in the physical payload."""
    by_word = {word: label for label, word in book.words}
    legend = LIBRARY[book.legend]
    cursor = 0
    while cursor < len(bit_text):
        start = cursor
        limit = min(len(bit_text), cursor + book.dialect.width)
        word_end = cursor + 1
        while word_end <= limit and bit_text[cursor:word_end] not in by_word:
            word_end += 1
        if word_end > limit:
            raise CardFault("broken-prefix", f"no complete prefix starts at bit {cursor}")
        label = by_word[bit_text[cursor:word_end]]
        cursor = word_end
        if label == ESCAPE:
            end = cursor + book.dialect.escape_width
            if end > len(bit_text):
                raise CardFault("broken-escape", "the tape ends inside a legend index")
            index = int(bit_text[cursor:end], 2)
            item = legend.numbered(index)
            if item is None or book.word(item.key) is not None:
                raise CardFault("bad-escape-index", "the extended index is unknown or received a direct word")
            label, cursor = item.key, end
        yield label, start, cursor


def interpret(book, bit_text):
    for label, _, _ in scan_words(book, bit_text):
        yield label


def book_budget(book):
    """Return capacity in equal-depth leaf slots, free even in an incomplete tree."""
    depth = book.dialect.width
    occupied = 0
    by_width = [0] * depth
    active = []
    for label, word in book.words:
        width = len(word)
        leaves = 1 << (depth - width)
        occupied += leaves
        by_width[width - 1] += 1
        active.append({"label": label, "word": word, "leaf_slots": leaves})
    return {
        "total_slots": 1 << depth, "occupied": occupied, "free": (1 << depth) - occupied,
        "width_counts": by_width, "words": active,
        "extended_index_bits": book.dialect.escape_width,
    }


def covered_legend(book):
    """List labels in the order installed on the device, including extended ones."""
    effective_width = widths(book)
    return tuple(
        {"label": tile.key, "legend_index": tile.index, "effective_width": effective_width[tile.key],
         "direct": book.word(tile.key) is not None}
        for tile in LIBRARY[book.legend].classes if tile.key in effective_width
    )


def book_info(book):
    return {
        "prefix_slots": book_budget(book),
        "legend_coverage": covered_legend(book),
    }
