"""The physical manifest and the fixed museum legend."""
from dataclasses import dataclass
import re
from types import MappingProxyType


class CardFault(ValueError):
    """A rejected desk action with a stable operator-facing diagnosis."""

    def __init__(self, code, detail):
        super().__init__(detail)
        self.code = code

    def as_dict(self):
        return {"error": self.code, "detail": str(self)}


@dataclass(frozen=True, slots=True)
class ClassTile:
    key: str
    index: int
    specimen: str
    drawer: str


@dataclass(frozen=True, slots=True)
class Legend:
    revision: str
    classes: tuple[ClassTile, ...]
    standard_keys: tuple[str, ...]

    def __post_init__(self):
        keys = {item.key for item in self.classes}
        if len(keys) != len(self.classes):
            raise ValueError("repeated legend class")
        if {item.index for item in self.classes} != set(range(len(keys))):
            raise ValueError("the legend must fill its zero-based index")
        if not 1 <= len(keys) <= 8 or not set(self.standard_keys) <= keys:
            raise ValueError("invalid standard legend coverage")

    def named(self, key):
        return next((item for item in self.classes if item.key == key), None)

    def numbered(self, index):
        return next((item for item in self.classes if item.index == index), None)


LIBRARY = MappingProxyType({
    "PL-4": Legend("PL-4", (
        ClassTile("a", 0, "clear rounded", "clear"),
        ClassTile("b", 1, "banded amber", "amber"),
        ClassTile("c", 2, "dark granular", "dark"),
        ClassTile("d", 3, "striped pale", "pale"),
        ClassTile("e", 4, "double band", "double"),
    ), ("a", "b", "c", "d")),
})


@dataclass(frozen=True, slots=True)
class Tile:
    name: str
    slots: int


@dataclass(frozen=True, slots=True)
class Manifest:
    case: str
    legend: str
    tiles: tuple[Tile, ...]

    def tile(self, name):
        return next((item for item in self.tiles if item.name == name), None)

    @property
    def class_map(self):
        return LIBRARY[self.legend]

    def as_dict(self):
        return {
            "case": self.case, "legend": self.legend,
            "tiles": [{"tile": tile.name, "slots": tile.slots} for tile in self.tiles],
        }


_COMPONENT = re.compile(r"[a-z0-9][a-z0-9-]{0,31}")
MAX_SLOTS = 4096
MAX_TILES = 64
