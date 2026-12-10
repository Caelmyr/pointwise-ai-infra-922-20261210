"""Application actions shared by the local command and the HTTP desk."""
from sandcard.alphabet.service import book_info, fixed_book, widths
from sandcard.cassette.service import build, load, space
from sandcard.exposure.service import group_inventory, intake
from sandcard.inventory.contracts import CardFault
from sandcard.inventory.service import exact_fields, parse_manifest, report
from sandcard.population.service import evidence_report, length_projection
from sandcard.readers.service import check_shelf_pick, consume_frame, installed_desks, reader_status
from sandcard.shelf.service import Shelf

ROUTES = (
    ("GET", "/healthz"), ("GET", "/routes"), ("GET", "/desks"),
    ("POST", "/manifest"), ("GET", "/manifest/{case}"),
    ("POST", "/scan/{case}"), ("GET", "/counts/{case}"),
    ("GET", "/inspect/{case}/{tile}"), ("GET", "/baseline-layout/{case}"),
    ("POST", "/stamp/{case}/{serial}"), ("GET", "/box/{case}/{serial}"),
    ("POST", "/pull/{case}/{serial}/{desk}"), ("GET", "/picklist/{case}/{serial}/{desk}"),
    ("POST", "/rack-check/{case}/{serial}/{desk}"),
)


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

    def stamp(self, case, serial):
        batch = self.shelf.snapshot(case)
        tape = build(batch, serial, fixed_book(batch.legend))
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
                    exact_fields(document, (), "stamp request")
                    return self.stamp(case_name, serial)
                case ["pull", case_name, serial, desk]:
                    exact_fields(document, (), "pull request")
                    return self.shelf.pick(case_name, serial, desk, consume_frame)
                case ["rack-check", case_name, serial, desk]:
                    return check_shelf_pick(self.shelf, case_name, serial, desk, document)
        raise CardFault("unknown-route", "see GET /routes for desk endpoints")
