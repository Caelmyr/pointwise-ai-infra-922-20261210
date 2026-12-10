from sandcard.alphabet.service import fixed_book
from sandcard.cassette.service import build
from sandcard.exercises import raw_example
from sandcard.exposure.service import normalize_upload
from sandcard.inventory.service import parse_manifest
from sandcard.population.service import census
from sandcard.station import Station


def sample(case="bench"):
    raw, scans = raw_example(case)
    manifest = parse_manifest(raw)
    return manifest, normalize_upload(manifest, scans)


def set_up_shelf(root, case="bench"):
    station = Station(root)
    raw, scans = raw_example(case)
    station.register(raw)
    station.submit(case, {"scans": scans})
    return station


def standard_tape():
    manifest, exposures = sample()
    return build(census(manifest, (exposures,)), "ordinary", fixed_book(manifest.legend))
