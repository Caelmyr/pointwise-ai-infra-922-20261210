"""On-disk cassette envelope and limits for a single recorded frame."""
from dataclasses import dataclass

MAGIC = b"PLCARD\x01\x00"
HEADER_LIMIT = 256 * 1024
MAX_WIRE_BYTES = 5


@dataclass(frozen=True, slots=True)
class Cassette:
    case: str
    serial: str
    inventory_sha256: str
    evidence_sha256: str
    sequence_sha256: str
    book: object
    locations: tuple
    useful_bits: int
    payload: bytes

    def header(self):
        return {
            "case": self.case, "serial": self.serial,
            "inventory_sha256": self.inventory_sha256,
            "evidence_sha256": self.evidence_sha256,
            "sequence_sha256": self.sequence_sha256,
            "book": self.book.as_dict(),
            "locations": [location.as_dict() for location in self.locations],
            "useful_bits": self.useful_bits,
        }

    def summary(self):
        return {
            "case": self.case, "serial": self.serial, "format": self.book.dialect.name,
            "legend": self.book.legend, "words": dict(self.book.words),
            "useful_bits": self.useful_bits, "payload_bytes": len(self.payload),
            "payload_hex": self.payload.hex(), "positions": len(self.locations),
            "evidence_sha256": self.evidence_sha256,
        }
