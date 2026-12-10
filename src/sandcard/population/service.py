"""Compile unweighted physical evidence into the one global integer census."""
from collections import Counter

from sandcard.exposure.service import check_marks, positions, proof
from sandcard.inventory.contracts import CardFault
from sandcard.inventory.service import fingerprint

from .contracts import Census


def _deduplicate(manifest, batches):
    accepted = {}
    for batch in batches:
        for exposure in batch:
            check_marks(manifest, exposure)
            previous = accepted.get(exposure.tile)
            if previous is not None and exposure != previous:
                raise CardFault("tile-conflict", f"two physical readings disagree for {exposure.tile}")
            accepted[exposure.tile] = exposure
    return accepted


def census(manifest, batches):
    accepted = _deduplicate(manifest, batches)
    ordered = [accepted[tile.name] for tile in manifest.tiles if tile.name in accepted]
    absent = tuple(tile.name for tile in manifest.tiles if tile.name not in accepted)
    observations = tuple(mark for exposure in ordered for mark in positions(exposure))
    counts = Counter(label for _, label in observations)
    inventory_id = fingerprint(manifest.as_dict())
    proof_id = fingerprint({
        "inventory": inventory_id,
        "tiles": [[exposure.tile, proof(exposure)["tile_sha256"]] for exposure in ordered],
    })
    batch = Census(
        manifest.case, manifest.legend, inventory_id, proof_id, absent, len(ordered),
        sum(len(exposure.marks) - exposure.useful for exposure in ordered),
        tuple((entry.key, counts[entry.key]) for entry in manifest.class_map.classes), observations,
    )
    tile_balance(manifest, batch)
    return batch


def ready(batch):
    if batch.absent:
        raise CardFault("awaiting-tiles", "awaiting physical tiles: " + ", ".join(batch.absent))
    if not batch.total:
        raise CardFault("no-labels", "all positions in this inventory are masked")
    return batch


def marginal_cost(frequencies, lengths):
    absent = [label for label, weight in frequencies.items() if weight and label not in lengths]
    if absent:
        raise CardFault("uncovered-class", f"the codebook cannot represent {', '.join(sorted(absent))}")
    return sum(weight * lengths[label] for label, weight in frequencies.items() if weight)


def sequence_identity(observations):
    return fingerprint([[position.tile, position.offset, label] for position, label in observations])


def order_identity(positions):
    return fingerprint([[position.tile, position.offset] for position in positions])


def reconcile_counts(batch, tokens):
    """Check exported physical labels as well as the histogram, returning its digest."""
    tokens = tuple(tokens)
    if batch.tokens != tokens:
        raise CardFault("misordered-pick", "decoded labels do not match the frozen physical order")
    return sequence_identity(zip(batch.physical_order, tokens))


def length_projection(batch, lengths, byte_limit):
    """Account for every nonzero label when pricing a particular wire table."""
    examined = []
    missing = []
    total = 0
    for label, frequency in batch.counts:
        if not frequency:
            continue
        width = lengths.get(label)
        if width is None:
            missing.append(label)
        else:
            if type(width) is not int or width < 1:
                raise CardFault("bad-width", f"invalid effective width for class {label}")
            total += frequency * width
        examined.append({"label": label, "observations": frequency, "width": width})
    byte_cost = None if missing else (total + 7) // 8
    return {
        "case": batch.case, "counts_sha256": fingerprint(dict(batch.counts)),
        "class_costs": examined, "uncovered": missing,
        "useful_bits": None if missing else total, "payload_bytes": byte_cost,
        "fits": batch.complete and batch.total > 0 and byte_cost is not None and byte_cost <= byte_limit,
    }


def check_archive(batch, *, inventory_id, evidence_id, legend, actual):
    """The archive checks membership, revision, and item order separately."""
    if batch.inventory_sha256 != inventory_id or batch.evidence_sha256 != evidence_id:
        raise CardFault("stale-evidence", "cannot file a tape for another frozen physical view")
    if batch.legend != legend:
        raise CardFault("mixed-legend", "cannot file a tape using another legend revision")
    if batch.observations != tuple(actual):
        raise CardFault("misordered-pick", "tape does not replay the archived positions and classifications")


def tile_balance(manifest, batch):
    expected = sum(tile.slots for tile in manifest.tiles)
    unseen = sum(manifest.tile(name).slots for name in batch.absent)
    if expected != batch.total + batch.masked + unseen:
        raise CardFault("position-balance", "observed, masked and unreported positions do not balance")
    return {"positions": expected, "masked": batch.masked, "unreported": unseen, "observed": batch.total}


def evidence_report(batch):
    """Expose physical endpoints and per-label witness spans for the scanner desk."""
    earliest = {}
    latest = {}
    for position, label in batch.observations:
        latest[label] = position.as_dict()
        earliest.setdefault(label, latest[label])
    spans = []
    for label, frequency in sorted(batch.counts, key=lambda entry: (-entry[1], entry[0])):
        if frequency:
            spans.append({"label": label, "count": frequency, "first": earliest[label], "last": latest[label]})
    return {**batch.view(), "source": {
        "labels": spans,
        "first": batch.physical_order[0].as_dict() if batch.total else None,
        "last": batch.physical_order[-1].as_dict() if batch.total else None,
        "order_sha256": order_identity(batch.physical_order),
    }}


def verify_marginal(batch, expected):
    measured = dict(batch.counts)
    if set(expected) != set(measured):
        raise CardFault("missing-class-counters", "validation requires all registered legend counters")
    return {label: measured[label] - expected[label] for label in measured}
