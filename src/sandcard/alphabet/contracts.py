"""Prefix protocols installed on the two existing readers."""
from dataclasses import dataclass
from types import MappingProxyType


ESCAPE = "*"
STANDARD = "museum-direct"
COMPATIBLE = "museum-escape"
DENSE = "cabinet-dense"


@dataclass(frozen=True, slots=True)
class Dialect:
    name: str
    width: int
    escape_width: int
    table: tuple[tuple[str, str], ...] | None


DIALECTS = MappingProxyType({
    STANDARD: Dialect(STANDARD, 2, 0, (("a", "00"), ("b", "01"), ("c", "10"), ("d", "11"))),
    COMPATIBLE: Dialect(COMPATIBLE, 2, 3, (("a", "00"), ("b", "01"), ("c", "10"), (ESCAPE, "11"))),
    DENSE: Dialect(DENSE, 3, 0, None),
})


@dataclass(frozen=True, slots=True)
class CodeBook:
    dialect: Dialect
    legend: str
    words: tuple[tuple[str, str], ...]

    def as_dict(self):
        return {"format": self.dialect.name, "legend": self.legend, "words": dict(self.words)}

    def word(self, label):
        return next((word for key, word in self.words if key == label), None)
