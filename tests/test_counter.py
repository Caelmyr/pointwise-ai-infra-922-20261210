from http.client import HTTPConnection
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import unittest

from sample_shop import set_up_shelf
from sandcard.exercises import raw_example, fuzz
from sandcard.socketdesk import DeskServer
from sandcard.station import Station


class TestConsole(unittest.TestCase):
    def test_cold_cli_reads_archived_result(self):
        with TemporaryDirectory() as tmp:
            first = subprocess.run([sys.executable, "-m", "sandcard", "--root", tmp, "demo"],
                                   check=True, capture_output=True, text=True)
            archive = subprocess.run([sys.executable, "-m", "sandcard", "--root", tmp, "request", "GET",
                                      "/picklist/bench/witness/store-four"], check=True, capture_output=True, text=True)
            self.assertEqual(json.loads(first.stdout)["picklist"]["items"], json.loads(archive.stdout)["items"])
            self.assertTrue(Path(tmp, "mounts.sqlite3").is_file())

    def test_http_delivery_and_errors_follow_same_route(self):
        with TemporaryDirectory() as tmp:
            station = Station(tmp)
            manifest, scans = raw_example("bench")
            with DeskServer(("127.0.0.1", 0), station, quiet=True) as server:
                thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
                thread.start()
                try:
                    def request(method, path, body=None):
                        conn = HTTPConnection(*server.server_address, timeout=3)
                        try:
                            conn.request(method, path, None if body is None else json.dumps(body), {"Content-Type": "application/json"})
                            result = conn.getresponse()
                            return result.status, json.loads(result.read())
                        finally:
                            conn.close()

                    self.assertEqual(request("GET", "/healthz")[0], 200)
                    self.assertEqual(request("POST", "/manifest", manifest)[0], 200)
                    self.assertEqual(request("POST", "/stamp/bench/run", {})[0], 409)
                    self.assertEqual(request("POST", "/scan/bench", {"scans": scans})[0], 200)
                    self.assertEqual(request("POST", "/stamp/bench/run", {})[1]["payload_bytes"], 2)
                    self.assertEqual(len(request("POST", "/pull/bench/run/mobile", {})[1]["items"]), 8)
                    self.assertEqual(request("GET", "/picklist/bench/run/outdoors")[0], 404)
                finally:
                    server.shutdown()
                    thread.join(timeout=3)

    def test_seeded_batch_oracle_includes_actual_independent_reads(self):
        result = fuzz(80, 1341)
        self.assertEqual(result["issued"], 78)
        self.assertEqual(result["all_masked"], 2)
        self.assertEqual(result, fuzz(80, 1341))

    def test_stamp_rejects_new_class_without_archiving_incomplete_tape(self):
        with TemporaryDirectory() as tmp:
            station = set_up_shelf(tmp, "ridge")
            from sandcard.inventory.contracts import CardFault
            with self.assertRaisesRegex(CardFault, "represent e"):
                station.request("POST", "/stamp/ridge/unready", {})
            with self.assertRaisesRegex(CardFault, "no sealed tape"):
                station.request("GET", "/box/ridge/unready")

    def test_inspect_reports_scan_state_for_physical_position_ranges(self):
        with TemporaryDirectory() as tmp:
            document, scans = raw_example("bench")
            station = Station(tmp)
            station.register(document)
            self.assertEqual(station.request("GET", "/inspect/bench/upper")["unreported"], 5)
            station.submit("bench", {"scans": scans[:1]})
            self.assertEqual(station.request("GET", "/inspect/bench/upper")["mask_ranges"], [[3, 4]])

    def test_wire_json_does_not_overwrite_evidence_or_accept_nonfinite_constants(self):
        from sandcard.inventory.contracts import CardFault
        from sandcard.socketdesk import parse_document
        for raw in ['{"scans":[],"scans":[]}', '{"offset":Infinity}', '{"offset":NaN}']:
            with self.subTest(raw=raw), self.assertRaisesRegex(CardFault, "valid JSON"):
                parse_document(raw)

    def test_bench_measures_a_real_partial_last_batch(self):
        from sandcard.exercises import bench
        measured = bench(1, Station, 8)
        self.assertEqual(measured["observations"], 48)
        self.assertGreater(measured["peak_python_bytes"], 0)
        self.assertGreater(measured["observations_per_second"], 0)
        self.assertGreater(measured["p95_seconds"], 0)
