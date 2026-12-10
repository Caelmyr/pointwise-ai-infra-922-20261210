"""Validate frozen inventories and give them a stable content identity."""
import hashlib
import json

from .contracts import CardFault, LIBRARY, MAX_SLOTS, MAX_TILES, Manifest, Tile, _COMPONENT


def component(value, field):
    if not isinstance(value, str) or _COMPONENT.fullmatch(value) is None:
        raise CardFault("bad-name", f"{field} must be a lowercase shelf component")
    return value


def dictionary(value, field):
    if not isinstance(value, dict):
        raise CardFault("bad-object", f"{field} must be a JSON object")
    return value


def exact_int(value, lower, upper, field):
    if type(value) is not int or not lower <= value <= upper:
        raise CardFault("bad-integer", f"{field} must be an integer in [{lower}, {upper}]")
    return value


def exact_fields(value, names, field):
    dictionary(value, field)
    missing = sorted(set(names) - value.keys())
    extra = sorted(value.keys() - set(names))
    if missing or extra:
        raise CardFault("bad-fields", f"{field} missing {missing}; unexpected {extra}")


def optional_fields(value, allowed, field):
    dictionary(value, field)
    extra = sorted(value.keys() - set(allowed))
    if extra:
        raise CardFault("bad-fields", f"{field} has unexpected {extra}")
    return value


def canonical(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode("ascii")


def fingerprint(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def digest_field(value, field):
    if (not isinstance(value, str) or len(value) != 64
            or any(character not in "0123456789abcdef" for character in value)):
        raise CardFault("bad-digest", f"{field} must contain 64 lowercase hexadecimal digits")
    return value


def parse_manifest(document):
    exact_fields(document, ("case", "legend", "tiles"), "manifest")
    case = component(document["case"], "case")
    legend = document["legend"]
    if not isinstance(legend, str) or legend not in LIBRARY:
        raise CardFault("unknown-legend", "the specified legend isn't on the museum shelf")
    entries = document["tiles"]
    if not isinstance(entries, list) or not 1 <= len(entries) <= MAX_TILES:
        raise CardFault("bad-inventory", f"register between 1 and {MAX_TILES} physical tiles")
    tiles = []
    used = set()
    for item in entries:
        exact_fields(item, ("tile", "slots"), "inventory tile")
        name = component(item["tile"], "tile")
        if name in used:
            raise CardFault("duplicate-tile", f"tile {name} occurs twice in the inventory")
        used.add(name)
        slots = exact_int(item["slots"], 1, MAX_SLOTS, "tile slots")
        tiles.append(Tile(name, slots))
    if sum(tile.slots for tile in tiles) > MAX_SLOTS:
        raise CardFault("large-inventory", f"a mount can contain up to {MAX_SLOTS} positions")
    return Manifest(case, legend, tuple(tiles))


def report(manifest):
    return {
        **manifest.as_dict(),
        "inventory_sha256": fingerprint(manifest.as_dict()),
        "positions": sum(tile.slots for tile in manifest.tiles),
        "drawers": {item.key: item.drawer for item in manifest.class_map.classes},
    }


def manifest_change(previous, candidate):
    """Explain a rejected second registration using the specific physical change."""
    changes = []
    if previous.legend != candidate.legend:
        changes.append(f"legend {previous.legend} to {candidate.legend}")
    before = {tile.name: tile.slots for tile in previous.tiles}
    after = {tile.name: tile.slots for tile in candidate.tiles}
    for tile_name, slots in before.items():
        if tile_name not in after:
            changes.append(f"removed {tile_name}")
        elif after[tile_name] != slots:
            changes.append(f"resized {tile_name} from {slots} to {after[tile_name]}")
    for tile_name in after.keys() - before.keys():
        changes.append(f"added {tile_name}")
    before_order = tuple(tile.name for tile in previous.tiles if tile.name in after)
    after_order = tuple(tile.name for tile in candidate.tiles if tile.name in before)
    if before_order != after_order:
        changes.append("changed pickup order")
    return sorted(changes)
