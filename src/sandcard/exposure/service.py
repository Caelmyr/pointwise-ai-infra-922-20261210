"""Normalize scanner submissions independent of worker ordering and masked values."""
from sandcard.inventory.contracts import CardFault, MAX_SLOTS
from sandcard.inventory.service import component, dictionary, exact_fields, exact_int, fingerprint

from .contracts import Exposure, Mark, SlidePosition


def parse_position(value):
    exact_fields(value, ("tile", "offset"), "physical position")
    return SlidePosition(component(value["tile"], "tile"), exact_int(value["offset"], 0, MAX_SLOTS-1, "offset"))


def parse_exposure(manifest, document):
    exact_fields(document, ("tile", "rows"), "scan")
    name = component(document["tile"], "tile")
    tile = manifest.tile(name)
    if tile is None:
        raise CardFault("unexpected-tile", f"tile {name} is absent from the frozen inventory")
    submitted = document["rows"]
    if not isinstance(submitted, list) or len(submitted) != tile.slots:
        raise CardFault("incomplete-tile", f"tile {name} needs one record for each of {tile.slots} positions")

    marks = {}
    for value in submitted:
        dictionary(value, "image row")
        offset = exact_int(value.get("offset"), 0, tile.slots - 1, "offset")
        if offset in marks:
            raise CardFault("duplicate-position", f"position {offset} occurs twice on tile {name}")
        valid = value.get("valid", True)
        if type(valid) is not bool:
            raise CardFault("bad-mask", f"valid at {name}/{offset} must be boolean")
        if not valid:
            marks[offset] = Mark(offset, None)
            continue
        code = value.get("label")
        if not isinstance(code, str) or manifest.class_map.named(code) is None:
            raise CardFault("unknown-class", f"position {name}/{offset} requires a registered label")
        marks[offset] = Mark(offset, code)

    return Exposure(name, tuple(marks[index] for index in range(tile.slots)))


def normalize_upload(manifest, scans):
    """Resolve exact resends before any part of an upload can reach the shelf."""
    if not isinstance(scans, list) or not 1 <= len(scans) <= 128:
        raise CardFault("bad-upload", "submit between 1 and 128 tile scans per upload")
    result = {}
    for raw in scans:
        evidence = parse_exposure(manifest, raw)
        if evidence.tile in result and result[evidence.tile] != evidence:
            raise CardFault("tile-conflict", f"upload changes tile {evidence.tile}")
        result[evidence.tile] = evidence
    return tuple(result[name] for name in sorted(result))


def proof(exposure):
    return {
        "tile": exposure.tile,
        "useful": exposure.useful,
        "masked": len(exposure.marks) - exposure.useful,
        "tile_sha256": fingerprint(exposure.as_dict()),
    }


def positions(exposure):
    return tuple(
        (SlidePosition(exposure.tile, mark.offset), mark.label)
        for mark in exposure.marks if not mark.covered
    )


def inspect(manifest, tile_name, exposure):
    """Distinguish an unreported physical tile from a recorded, covered position."""
    tile = manifest.tile(tile_name)
    if tile is None:
        raise CardFault("unexpected-tile", f"tile {tile_name} is not in this manifest")
    status = {"tile": tile.name, "physical_slots": tile.slots}
    if exposure is None:
        return {**status, "scanned": False, "unreported": tile.slots}
    if exposure.tile != tile.name:
        raise CardFault("unexpected-tile", "inspection row refers to a different tile")
    return {
        **status, **proof(exposure), "scanned": True, "unreported": 0,
        "visible_runs": visible_runs(exposure), "mask_ranges": mask_ranges(exposure),
    }


def visible_runs(exposure):
    """In-place runs let an operator locate a class without consulting a codebook."""
    runs = []
    for mark in exposure.marks:
        if mark.covered:
            continue
        if runs and runs[-1]["stop"] == mark.offset and runs[-1]["label"] == mark.label:
            runs[-1]["stop"] = mark.offset + 1
        else:
            runs.append({"start": mark.offset, "stop": mark.offset + 1, "label": mark.label})
    return runs


def mask_ranges(exposure):
    ranges = []
    for mark in exposure.marks:
        if not mark.covered:
            continue
        if ranges and ranges[-1][1] == mark.offset:
            ranges[-1][1] += 1
        else:
            ranges.append([mark.offset, mark.offset + 1])
    return ranges


def check_marks(manifest, exposure):
    tile = manifest.tile(exposure.tile)
    if tile is None:
        raise CardFault("unexpected-tile", f"{exposure.tile} belongs to a different manifest")
    if len(exposure.marks) != tile.slots:
        raise CardFault("incomplete-tile", f"{exposure.tile} does not cover the declared positions")
    for index, mark in enumerate(exposure.marks):
        if mark.offset != index:
            raise CardFault("bad-position-order", f"normalized tile {tile.name} has an invalid offset at {index}")
        if not mark.covered and manifest.class_map.named(mark.label) is None:
            raise CardFault("unknown-class", f"normalized position {tile.name}/{index} has no legend entry")
    return tile


def intake(manifest, document):
    exact_fields(document, ("scans",), "upload")
    return normalize_upload(manifest, document["scans"])


def group_inventory(exposures):
    report = {"tiles": [], "positions": 0, "useful": 0, "masked": 0, "blank": []}
    for exposure in exposures:
        detail = proof(exposure)
        report["tiles"].append(detail["tile"])
        if not detail["useful"]:
            report["blank"].append(detail["tile"])
        report["positions"] += len(exposure.marks)
        report["useful"] += detail["useful"]
        report["masked"] += detail["masked"]
    return report
