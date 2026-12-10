"""Repeatable public sample, performance run and independent batch oracle."""
from collections import Counter
from math import ceil
import random
from tempfile import TemporaryDirectory
from time import perf_counter
import tracemalloc

from sandcard.alphabet.service import fixed_book
from sandcard.cassette.service import build, dump
from sandcard.exposure.service import parse_exposure
from sandcard.inventory.service import parse_manifest
from sandcard.population.service import census, evidence_report, verify_marginal
from sandcard.readers.service import consume_frame


def raw_example(case):
    if case == "ridge":
        tiles = (("west-field", "abaaa-"), ("center", "bcaa-d"), ("east-tip", "aabceb"))
    else:
        tiles = (("upper", "acb-a"), ("lower", "d-abd"))
    return (
        {"case": case, "legend": "PL-4", "tiles": [{"tile": name, "slots": len(text)} for name, text in tiles]},
        [{"tile": name, "rows": [
            {"offset": i, "label": char} if char != "-" else {"offset": i, "valid": False, "label": "glare"}
            for i, char in enumerate(text)
        ]} for name, text in tiles],
    )


def demo(root, factory):
    station = factory(root)
    manifest, scans = raw_example("bench")
    station.request("POST", "/manifest", manifest)
    for scan in reversed(scans):
        station.request("POST", "/scan/bench", {"scans": [scan]})
    counts = station.request("GET", "/counts/bench")
    tape = station.request("POST", "/stamp/bench/witness", {})
    picks = station.request("POST", "/pull/bench/witness/store-four", {})
    recovered = factory(root).request("GET", "/picklist/bench/witness/store-four")
    return {"counts": counts, "box": tape, "picklist": picks, "cold_read_matches": recovered == {
        key: value for key, value in picks.items() if key != "recorded"
    }}


def verify_order(batch, ordered):
    expected = tuple(entry for scan in ordered for entry in scan if entry != "-")
    frequencies = Counter(expected)
    if expected != batch.tokens or any(verify_marginal(batch, {label: frequencies[label] for label, _ in batch.counts}).values()):
        raise AssertionError("batch census disagrees with positional oracle")


def fuzz(rounds, seed):
    rng = random.Random(seed)
    issued = all_masked = 0
    for _ in range(rounds):
        texts = ["".join(rng.choices("abcd-", k=rng.randint(1, 4))) for _ in range(rng.randint(1, 5))]
        manifest = parse_manifest({"case": "fuzz", "legend": "PL-4", "tiles": [
            {"tile": f"cell-{i}", "slots": len(text)} for i, text in enumerate(texts)
        ]})
        scans = []
        for tile, text in zip(manifest.tiles, texts):
            rows = [{"offset": i, "label": label, "valid": label != "-"} for i, label in enumerate(text)]
            rng.shuffle(rows)
            scans.append(parse_exposure(manifest, {"tile": tile.name, "rows": rows}))
        rerun = scans + [rng.choice(scans)]
        rng.shuffle(rerun)
        width = rng.randint(1, 5)
        batch = census(manifest, (rerun[i:i + width] for i in range(0, len(rerun), width)))
        verify_order(batch, texts)
        if not batch.total:
            all_masked += 1
            continue
        tape = build(batch, "oracle", fixed_book(batch.legend))
        decoded = consume_frame(dump(tape), "store-four")
        if tuple(item["label"] for item in decoded["items"]) != batch.tokens or tape.useful_bits != 2 * batch.total:
            raise AssertionError("tape read-back disagrees with oracle")
        issued += 1
    return {"rounds": rounds, "seed": seed, "issued": issued, "all_masked": all_masked}


def benchmark_mount(card, tiles):
    """A fixed observation mapping also serves as the bench's independent integer oracle."""
    specs = []
    scans = []
    for i in range(tiles):
        name = f"field-{i:02}"
        specs.append({"tile": name, "slots": 8})
        rows = []
        for offset in range(8):
            if offset == 3 or offset == 7:
                rows.append({"offset": offset, "valid": False})
            else:
                label = "abcd"[(i + offset) % 4]
                rows.append({"offset": offset, "label": label})
        scans.append({"tile": name, "rows": rows})
    return {"case": card, "legend": "PL-4", "tiles": specs}, scans


def _measure_round(station, index, tiles):
    start = perf_counter()
    name = f"batch-{index}"
    manifest, scans = benchmark_mount(name, tiles)
    station.register(manifest)
    reverse = list(reversed(scans))
    for i in range(0, tiles, 7):
        station.submit(name, {"scans": reverse[i:i + 7]})
    batch = station.shelf.snapshot(name)
    proof = evidence_report(batch)
    if proof["count"] != tiles * 6 or proof["masked"] != tiles * 2:
        raise AssertionError("bench census differs from its fixed physical positions")
    if not proof["complete"] or batch.physical_order[0].tile != "field-00":
        raise AssertionError("bench did not preserve the complete manifest order")
    return perf_counter() - start, proof["count"]


def bench(rounds, factory, tiles=16):
    """Measure actual ingestion and census at a configurable number of physical tiles."""
    durations = []
    count = 0
    tracemalloc.start()
    try:
        start = perf_counter()
        with TemporaryDirectory(prefix="sandcard-bench-") as directory:
            station = factory(directory)
            for i in range(rounds):
                elapsed, recorded = _measure_round(station, i, tiles)
                durations.append(elapsed)
                count += recorded
        seconds = perf_counter() - start
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    p95 = sorted(durations)[ceil(len(durations) * .95) - 1]
    return {
        "rounds": rounds, "tiles_per_round": tiles, "observations": count,
        "seconds": round(seconds, 6), "p95_seconds": round(p95, 6),
        "observations_per_second": round(count / seconds, 2), "peak_python_bytes": peak,
    }
