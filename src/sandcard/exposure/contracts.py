"""An observation plate gives one fact (including mask) per declared position."""
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Mark:
    offset: int
    label: str | None

    @property
    def covered(self):
        return self.label is None

    def as_dict(self):
        if self.covered:
            return {"offset": self.offset, "valid": False}
        return {"offset": self.offset, "label": self.label}


@dataclass(frozen=True, slots=True)
class Exposure:
    tile: str
    marks: tuple[Mark, ...]

    def as_dict(self):
        return {"tile": self.tile, "rows": [mark.as_dict() for mark in self.marks]}

    @property
    def useful(self):
        return sum(not mark.covered for mark in self.marks)


@dataclass(frozen=True, slots=True)
class SlidePosition:
    tile: str
    offset: int

    def as_dict(self):
        return {"tile": self.tile, "offset": self.offset}
