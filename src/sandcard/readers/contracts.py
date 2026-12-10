"""The two physical reader profiles and their certified output drawers."""
from dataclasses import dataclass
from types import MappingProxyType

from sandcard.alphabet.contracts import COMPATIBLE, DENSE, STANDARD


@dataclass(frozen=True, slots=True)
class Desk:
    name: str
    hardware: str
    formats: tuple[str, ...]
    width: int
    payload_limit: int
    drawers: frozenset[str]

    def as_dict(self):
        return {
            "desk": self.name, "hardware": self.hardware,
            "formats": list(self.formats), "width": self.width,
            "payload_limit": self.payload_limit, "drawers": sorted(self.drawers),
        }


_DRAWERS = frozenset(("clear", "amber", "dark", "pale", "double"))
DESKS = MappingProxyType({
    "store-four": Desk("store-four", "fixed wired reader", (STANDARD, COMPATIBLE), 2, 5, _DRAWERS),
    "mobile": Desk("mobile", "cabinet loading reader", (STANDARD, COMPATIBLE, DENSE), 3, 4, _DRAWERS),
})


@dataclass(frozen=True, slots=True)
class Pick:
    tile: str
    offset: int
    label: str
    drawer: str
    from_bit: int
    until_bit: int

    def as_dict(self):
        return {
            "tile": self.tile, "offset": self.offset, "label": self.label, "drawer": self.drawer,
            "from_bit": self.from_bit, "until_bit": self.until_bit,
        }


@dataclass(frozen=True, slots=True)
class PickRun:
    desk: Desk
    tape_sha256: str
    case: str
    serial: str
    format: str
    legend: str
    bits: int
    picks: tuple[Pick, ...]

    def report(self):
        grouped = {drawer: 0 for drawer in sorted(self.desk.drawers)}
        for pick in self.picks:
            grouped[pick.drawer] += 1
        return {
            "desk": self.desk.name, "tape_sha256": self.tape_sha256,
            "case": self.case, "serial": self.serial, "format": self.format,
            "legend": self.legend, "bits": self.bits,
            "items": [pick.as_dict() for pick in self.picks], "drawers": grouped,
        }
