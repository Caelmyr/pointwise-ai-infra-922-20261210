"""Mount the actual archived byte frame and independently issue a picklist."""
from hashlib import sha256

from sandcard.cassette.service import cassette_trace, load, portable_frame
from sandcard.inventory.contracts import CardFault, LIBRARY
from sandcard.inventory.service import component, exact_fields

from .contracts import DESKS, Pick, PickRun


def find_desk(name):
    component(name, "desk")
    if name not in DESKS:
        raise CardFault("desk-missing", f"desk {name} is not installed")
    return DESKS[name]


def check_slot(tape, desk):
    occupied = len(tape.payload)
    if occupied > desk.payload_limit:
        raise CardFault("slot-capacity", f"desk {desk.name} fits {desk.payload_limit} payload bytes, cassette uses {occupied}")
    if tape.book.dialect.name not in desk.formats:
        raise CardFault("desk-format", f"desk {desk.name} cannot load {tape.book.dialect.name}")
    if any(len(word) > desk.width for _, word in tape.book.words):
        raise CardFault("desk-width", f"a prefix is wider than desk {desk.name}'s reader")


def desk_compatibility(tape):
    """Report every installed desk's actual slot/format decision for a frame."""
    result = {}
    for name, desk in DESKS.items():
        try:
            check_slot(tape, desk)
        except CardFault as error:
            result[name] = {"mountable": False, **error.as_dict()}
        else:
            result[name] = {"mountable": True, "payload_limit": desk.payload_limit,
                            "width": desk.width, "hardware": desk.hardware}
    return result


def _sort(observations, legend, desk):
    items = []
    last_offset = {}
    active_tile = None
    for position, label, from_bit, until_bit in observations:
        if position.tile != active_tile and position.tile in last_offset:
            raise CardFault("tile-order", "pick positions return to a previous physical tile")
        predecessor = last_offset.get(position.tile, -1)
        if position.offset <= predecessor:
            raise CardFault("position-order", f"pick positions run backwards on {position.tile}")
        last_offset[position.tile] = position.offset
        active_tile = position.tile
        tile = legend.named(label)
        if tile is None or tile.drawer not in desk.drawers:
            raise CardFault("drawer-missing", f"desk {desk.name} has no drawer for class {label}")
        items.append(Pick(position.tile, position.offset, label, tile.drawer, from_bit, until_bit))
    return tuple(items)


def mount(frame, desk):
    tape = load(frame)
    check_slot(tape, desk)
    picks = _sort(cassette_trace(tape), LIBRARY[tape.book.legend], desk)
    return PickRun(
        desk, sha256(frame).hexdigest(), tape.case, tape.serial, tape.book.dialect.name,
        tape.book.legend, tape.useful_bits, picks,
    )


def consume_frame(frame, desk_name):
    report = mount(frame, find_desk(desk_name)).report()
    return {**report, "rack": group_picks(report)}


def reader_status(tape):
    result = {}
    for name, desk in DESKS.items():
        try:
            check_slot(tape, desk)
        except CardFault as error:
            result[name] = error.as_dict()
        else:
            result[name] = {"mountable": True, "payload_limit": desk.payload_limit}
    return result


def group_picks(picklist):
    """Return a rack manifest that can be carried with the independent pick order."""
    drawers = {drawer: [] for drawer in picklist["drawers"]}
    for item in picklist["items"]:
        slot = {"tile": item["tile"], "offset": item["offset"], "label": item["label"]}
        drawers[item["drawer"]].append(slot)
    return [
        {"drawer": drawer, "items": slots, "count": len(slots)}
        for drawer, slots in sorted(drawers.items()) if slots
    ]


def counter_check(picklist, expected):
    """After a cold read, check whether the user loaded the intended drawer set."""
    observed = picklist["drawers"]
    if not isinstance(expected, dict) or set(expected) != set(observed):
        raise CardFault("drawer-inventory", "drawer check must include every installed drawer")
    differences = []
    for name, count in sorted(observed.items()):
        declared = expected[name]
        if type(declared) is not int or declared < 0:
            raise CardFault("drawer-inventory", f"drawer {name} requires a nonnegative integer count")
        if declared != count:
            differences.append({"drawer": name, "loaded": declared, "picked": count})
    return {"matches": not differences, "differences": differences, "tape_sha256": picklist["tape_sha256"]}


def installed_desks():
    return {"desks": [desk.as_dict() for desk in DESKS.values()]}


def mount_file(path, desk):
    """A destination receives an exported artifact and opens it in isolation."""
    return consume_frame(portable_frame(path), desk)


def check_shelf_pick(shelf, case, serial, desk, requested):
    exact_fields(requested, ("drawers",), "drawer check")
    device = find_desk(desk)
    picklist = shelf.picklist(case, serial, device.name)
    if picklist["desk"] != device.name:
        raise CardFault("wrong-reader", "stored picklist belongs to a different reader")
    result = counter_check(picklist, requested["drawers"])
    result["desk"] = device.name
    result["serial"] = picklist["serial"]
    return result
