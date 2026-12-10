"""Seal physical order into a portable tape, never counting byte fill as evidence."""
from hashlib import sha256
import json
import os
from tempfile import NamedTemporaryFile

from sandcard.alphabet.service import interpret, parse_book, scan_words, widths, wire_word
from sandcard.exposure.service import parse_position
from sandcard.inventory.contracts import CardFault, MAX_SLOTS
from sandcard.inventory.service import canonical, component, digest_field, exact_fields, exact_int
from sandcard.population.service import marginal_cost, ready, reconcile_counts, sequence_identity

from .contracts import Cassette, HEADER_LIMIT, MAGIC, MAX_WIRE_BYTES

_FIELDS = (
    "case", "serial", "inventory_sha256", "evidence_sha256", "sequence_sha256",
    "book", "locations", "useful_bits",
)


def _pack_bits(text):
    return bytes(int(text[i:i + 8].ljust(8, "0"), 2) for i in range(0, len(text), 8))


def _read_bits(payload, count):
    if len(payload) != (count + 7) // 8:
        raise CardFault("payload-length", "stored byte count and useful bit count disagree")
    text = "".join(f"{byte:08b}" for byte in payload)
    if "1" in text[count:]:
        raise CardFault("nonzero-fill", "the cassette has nonzero byte fill")
    return text[:count]


def build(batch, serial, book):
    ready(batch)
    component(serial, "serial")
    if book.legend != batch.legend:
        raise CardFault("mixed-legend", "codebook and sealed mount use different legends")
    cost = marginal_cost(dict(batch.counts), widths(book))
    if cost > MAX_WIRE_BYTES * 8:
        raise CardFault("box-capacity", f"{cost} useful bits exceed the {MAX_WIRE_BYTES} byte tape allowance")
    text = "".join(wire_word(book, token) for token in batch.tokens)
    tape = Cassette(
        batch.case, serial, batch.inventory_sha256, batch.evidence_sha256,
        reconcile_counts(batch, interpret(book, text)), book, batch.physical_order,
        len(text), _pack_bits(text),
    )
    if len(text) != cost:
        raise CardFault("wire-cost", "computed cost does not match the produced bit stream")
    return tape


def dump(tape):
    header = canonical(tape.header())
    body = MAGIC + len(header).to_bytes(4, "big") + header + tape.payload
    return body + sha256(body).digest()


def load(raw):
    bottom = len(MAGIC) + 4
    if len(raw) < bottom + 32 or not raw.startswith(MAGIC):
        raise CardFault("bad-tape", "cassette magic or minimum size is invalid")
    header_size = int.from_bytes(raw[len(MAGIC):bottom], "big")
    stop = bottom + header_size
    if not 1 <= header_size <= HEADER_LIMIT or stop > len(raw) - 32:
        raise CardFault("bad-tape", "the cassette header length is outside this frame")
    if sha256(raw[:-32]).digest() != raw[-32:]:
        raise CardFault("tape-checksum", "cassette bytes differ from the sealed frame")
    try:
        header = json.loads(raw[bottom:stop])
    except (UnicodeError, ValueError) as error:
        raise CardFault("bad-header", "cassette header is not valid JSON") from error
    exact_fields(header, _FIELDS, "cassette header")
    if canonical(header) != raw[bottom:stop]:
        raise CardFault("bad-header", "cassette header is not in its frozen canonical form")
    locations = header["locations"]
    if not isinstance(locations, list) or not 1 <= len(locations) <= MAX_SLOTS:
        raise CardFault("bad-locations", "a cassette requires a bounded physical location table")
    positions = tuple(parse_position(value) for value in locations)
    if len(set(positions)) != len(positions):
        raise CardFault("duplicate-position", "the cassette repeats a physical position")
    bits = exact_int(header["useful_bits"], 1, MAX_WIRE_BYTES * 8, "useful_bits")
    payload = raw[stop:-32]
    _read_bits(payload, bits)
    return Cassette(
        component(header["case"], "case"), component(header["serial"], "serial"),
        digest_field(header["inventory_sha256"], "inventory_sha256"),
        digest_field(header["evidence_sha256"], "evidence_sha256"),
        digest_field(header["sequence_sha256"], "sequence_sha256"),
        parse_book(header["book"]), positions, bits, payload,
    )


def replay(tape):
    trace = cassette_trace(tape)
    return tuple((location, label) for location, label, _, _ in trace)


def cassette_trace(tape):
    events = tuple(scan_words(tape.book, _read_bits(tape.payload, tape.useful_bits)))
    if len(events) != len(tape.locations):
        raise CardFault("position-count", "the tape did not decode one label per physical position")
    actual = tuple((location, event[0]) for location, event in zip(tape.locations, events))
    if sequence_identity(actual) != tape.sequence_sha256:
        raise CardFault("sequence-checksum", "decoded tape differs from the frozen pick sequence")
    return tuple((location, *event) for location, event in zip(tape.locations, events))


def portable_frame(path):
    """Bound a standalone frame read regardless of what file is at the chosen path."""
    allowance = len(MAGIC) + 4 + HEADER_LIMIT + MAX_WIRE_BYTES + sha256().digest_size
    with path.open("rb") as handle:
        raw = handle.read(allowance + 1)
    if len(raw) > allowance:
        raise CardFault("oversized-frame", "portable tape exceeds the cassette reading allowance")
    return raw


def space(tape):
    allocated = 8 * len(tape.payload)
    frame = dump(tape)
    return {
        "frame_bytes": len(frame),
        "payload_bytes": len(tape.payload),
        "frame_sha256": sha256(frame).hexdigest(),
        "positions": len(tape.locations),
        "fill_bits": allocated - tape.useful_bits,
        "unused_slot_bytes": MAX_WIRE_BYTES - len(tape.payload),
    }


def copy_frame(raw, output):
    """Write the exact archived bytes and refuse to overwrite a previous delivery."""
    tape = load(raw)
    temp = None
    try:
        with NamedTemporaryFile(dir=output.parent, prefix=".card-", delete=False) as handle:
            temp = handle.name
            handle.write(raw)
            handle.flush()
            os.fsync(handle.fileno())
        os.link(temp, output)
    finally:
        if temp is not None:
            os.unlink(temp)
    return {"file": str(output), "bytes": len(raw), "frame_sha256": sha256(raw).hexdigest(),
            "payload_bytes": len(tape.payload)}
