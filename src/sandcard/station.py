"""Application actions shared by the local command and the HTTP desk."""
from sandcard.alphabet.contracts import COMPATIBLE, DENSE, STANDARD
from sandcard.alphabet.service import book_info, dense_book, fixed_book, widths
from sandcard.cassette.service import build, load, space
from sandcard.exposure.service import group_inventory, intake
from sandcard.inventory.contracts import CardFault
from sandcard.inventory.service import exact_fields, optional_fields, parse_manifest, report
from sandcard.population.service import evidence_report, length_projection, marginal_cost, ready
from sandcard.readers.service import check_shelf_pick, consume_frame, desk_compatibility, installed_desks, reader_status
from sandcard.shelf.service import Shelf

ROUTES = (
    ("GET", "/healthz"), ("GET", "/routes"), ("GET", "/desks"),
    ("POST", "/manifest"), ("GET", "/manifest/{case}"),
    ("POST", "/scan/{case}"), ("GET", "/counts/{case}"),
    ("GET", "/inspect/{case}/{tile}"), ("GET", "/baseline-layout/{case}"),
    ("GET", "/box-plans/{case}"),
    ("POST", "/stamp/{case}/{serial}"), ("GET", "/box/{case}/{serial}"),
    ("POST", "/pull/{case}/{serial}/{desk}"), ("GET", "/picklist/{case}/{serial}/{desk}"),
    ("POST", "/rack-check/{case}/{serial}/{desk}"),
)

# Wired desks accept at most five payload bytes; the mobile slot holds four.
STAMP_FORMATS = (STANDARD, COMPATIBLE, DENSE)


class Station:
    def __init__(self, root):
        self.shelf = Shelf(root)

    def register(self, document):
        manifest = parse_manifest(document)
        return {**report(manifest), "stored": self.shelf.register(manifest)}

    def submit(self, case, document):
        manifest = self.shelf.manifest(case)
        scans = intake(manifest, document)
        return {"case": case, "scans": self.shelf.submit(case, scans), "group": group_inventory(scans)}

    def plan_book(self, batch, format_name):
        """Resolve one installed wire table against the frozen census."""
        if format_name not in STAMP_FORMATS:
            raise CardFault("unknown-format", f"choose one of: {', '.join(STAMP_FORMATS)}")
        if format_name == DENSE:
            book = dense_book(batch.legend, dict(batch.counts))
        else:
            book = fixed_book(batch.legend, format_name)
        cost = marginal_cost(dict(batch.counts), widths(book))
        payload_bytes = (cost + 7) // 8
        return {
            "format": format_name, "book": book,
            "useful_bits": cost, "payload_bytes": payload_bytes,
            "within_five_bytes": payload_bytes <= 5,
            "projection": length_projection(batch, widths(book), 5),
        }

    def box_plans(self, case):
        batch = self.shelf.snapshot(case)
        plans = []
        for format_name in STAMP_FORMATS:
            try:
                plan = self.plan_book(batch, format_name)
                if not plan["within_five_bytes"]:
                    raise CardFault("box-capacity",
                                    f"{plan['payload_bytes']} payload bytes exceed the five byte tape allowance")
                preview = build(batch, f"plan-{format_name}", plan["book"])
            except CardFault as error:
                plans.append({"format": format_name, "feasible": False, "error": error.as_dict()})
                continue
            devices = desk_compatibility(preview)
            plans.append({
                "format": format_name, "feasible": True,
                "legend": batch.legend, "words": dict(plan["book"].words),
                "useful_bits": plan["useful_bits"], "payload_bytes": plan["payload_bytes"],
                "within_five_bytes": plan["within_five_bytes"],
                "class_costs": plan["projection"]["class_costs"],
                "compatible_desks": sorted(name for name, status in devices.items() if status["mountable"]),
                "devices": devices,
            })
        feasible = [plan for plan in plans if plan["feasible"]]
        cheapest = min(feasible, key=lambda plan: plan["useful_bits"])["format"] if feasible else None
        return {
            "case": case, "complete": batch.complete, "observed": batch.total, "masked": batch.masked,
            "counts": dict(batch.counts), "plans": plans,
            "minimum_useful_bits_format": cheapest,
        }

    def stamp(self, case, serial, format_name=STANDARD):
        batch = self.shelf.snapshot(case)
        book = self.plan_book(ready(batch), format_name)["book"]
        tape = build(batch, serial, book)
        return {**tape.summary(), "devices": reader_status(tape), "stored": self.shelf.record(tape)}

    def box(self, case, serial):
        tape = load(self.shelf.frame(case, serial))
        return {**tape.summary(), "devices": reader_status(tape), "storage": space(tape),
                **book_info(tape.book)}

    def request(self, method, path, document=None):
        """Dispatch canonical path segments without letting names become filesystem paths."""
        if not path.startswith("/") or path.endswith("/") or "//" in path:
            raise CardFault("unknown-route", "see GET /routes for desk endpoints")
        route = path[1:].split("/")
        verb = method.upper()
        if verb == "GET":
            match route:
                case ["healthz"]:
                    return {"ok": True, "station": "sandcard"}
                case ["routes"]:
                    return {"routes": [{"method": method, "path": path} for method, path in ROUTES]}
                case ["desks"]:
                    return installed_desks()
                case ["manifest", case_name]:
                    return report(self.shelf.manifest(case_name))
                case ["counts", case_name]:
                    return evidence_report(self.shelf.snapshot(case_name))
                case ["inspect", case_name, tile]:
                    return self.shelf.inspection(case_name, tile)
                case ["baseline-layout", case_name]:
                    batch = self.shelf.snapshot(case_name)
                    return length_projection(batch, widths(fixed_book(batch.legend)), 5)
                case ["box-plans", case_name]:
                    return self.box_plans(case_name)
                case ["box", case_name, serial]:
                    return self.box(case_name, serial)
                case ["picklist", case_name, serial, desk]:
                    return self.shelf.picklist(case_name, serial, desk)
        if verb == "POST":
            match route:
                case ["manifest"]:
                    return self.register(document)
                case ["scan", case_name]:
                    return self.submit(case_name, document)
                case ["stamp", case_name, serial]:
                    optional_fields(document, ("format",), "stamp request")
                    return self.stamp(case_name, serial, document.get("format", STANDARD))
                case ["pull", case_name, serial, desk]:
                    exact_fields(document, (), "pull request")
                    return self.shelf.pick(case_name, serial, desk, consume_frame)
                case ["rack-check", case_name, serial, desk]:
                    return check_shelf_pick(self.shelf, case_name, serial, desk, document)
        raise CardFault("unknown-route", "see GET /routes for desk endpoints")
