"""The batch projection carries explicit membership as well as frequencies."""
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Census:
    case: str
    legend: str
    inventory_sha256: str
    evidence_sha256: str
    absent: tuple[str, ...]
    tiles_seen: int
    masked: int
    counts: tuple[tuple[str, int], ...]
    observations: tuple[tuple[object, str], ...]

    @property
    def complete(self):
        return not self.absent

    @property
    def tokens(self):
        return tuple(label for _, label in self.observations)

    @property
    def physical_order(self):
        return tuple(position for position, _ in self.observations)

    @property
    def total(self):
        return len(self.observations)

    def view(self):
        return {
            "case": self.case, "legend": self.legend, "inventory_sha256": self.inventory_sha256,
            "evidence_sha256": self.evidence_sha256,
            "complete": self.complete, "absent": list(self.absent), "tiles_seen": self.tiles_seen,
            "masked": self.masked, "count": self.total, "counts": dict(self.counts),
        }
