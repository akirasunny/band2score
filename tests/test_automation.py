import json
from pathlib import Path
import struct
import unittest

from band2score.cli import inspect_project
from band2score.parser.automation import TERMINATOR
from band2score.parser.decoder import REGION, SEQUENCE, decode
from band2score.parser.project import MAGIC


def point(parameter=7, variant=32, flags=64):
    time = (38400 << 16) + 32768
    return (bytes([176, variant]) + time.to_bytes(6, "little")
            + struct.pack("<II", (80 << 24) + (1 << 22), parameter | flags << 24))


def region(owner, cells, declared=None, region_id=21):
    name = b"*Automation"
    header = bytearray(54 + len(name) + 314)
    header[:10] = REGION
    struct.pack_into("<I", header, 10, region_id)
    struct.pack_into("<H", header, 52, len(name))
    header[54:54 + len(name)] = name
    struct.pack_into("<I", header, len(header) - 111, owner)
    seq = bytearray(36)
    seq[:6] = SEQUENCE
    struct.pack_into("<I", seq, 10, region_id)
    struct.pack_into("<I", seq, 28, len(cells) if declared is None else declared)
    return header + seq + cells


def environment(track_id):
    header = bytearray(201)
    header[:10] = bytes.fromhex("69766e450c0014000000")
    struct.pack_into("<I", header, 10, track_id)
    struct.pack_into("<H", header, 194, 5)
    header[196:] = b"Piano"
    return header


class AutomationTests(unittest.TestCase):
    def test_full_owner_id_similar_names_and_multiple_blocks(self):
        data = MAGIC + environment(1) + environment(257)
        for owner in (1, 257, 257):
            data += region(owner, point() + TERMINATOR)
        records = decode(data)["records"]
        self.assertEqual([r["track_id"] for r in records], [1, 257, 257])
        for r in records:
            self.assertEqual(r["track_name"], "Piano")
            lane = r["automation"]
            self.assertEqual(lane["diagnostics"], [])
            c, last = lane["cells"]
            self.assertEqual(last["kind"], "terminator")
            self.assertEqual((c["kind"], c["project_tick_candidate"], c["value"]), ("volume", .5, 80.25))
            self.assertEqual(data[c["offset"]:c["offset"] + 16], point())

    def test_fixed_point_upper_boundary(self):
        cells = bytearray(point() * 2)
        struct.pack_into("<I", cells, 8, 0x7fffffff)
        struct.pack_into("<I", cells, 24, 0x80000000)
        block, = decode(MAGIC + region(1, cells + TERMINATOR))["records"]
        maximum, invalid, _ = block["automation"]["cells"]
        self.assertEqual(maximum["value"], 128 - 2**-24)
        self.assertEqual(invalid["kind"], "value_out_of_range")

    def test_mixed_unknowns_and_terminal_order(self):
        cells = point(10) + point(variant=1) + point(flags=8) + bytes(16) + TERMINATOR + point()
        data = MAGIC + environment(257) * 2 + region(257, cells)
        record, = decode(data)["records"]
        self.assertNotIn("track_id", record)
        self.assertEqual(record["payload_hex"], cells.hex())
        self.assertEqual([d["reason"] for d in record["automation"]["diagnostics"]],
                         ["unknown_parameter", "unknown_variant", "unknown_variant", "unknown_record",
                          "after_terminator", "ambiguous_owner"])

    def test_incomplete_blocks_preserve_available_bytes_and_following_region(self):
        for payload, declared, reasons in (
            (b"", 0, ["missing_terminator"]), (TERMINATOR, 16, []),
            (point() + b"abc", 32, ["invalid_payload_length", "missing_terminator"]),
            (point(), 16, ["missing_terminator"]),
        ):
            with self.subTest(declared=declared, size=len(payload)):
                data = MAGIC + region(7, payload, declared) + region(8, TERMINATOR)
                first, second = decode(data)["records"]
                self.assertEqual(first["payload_hex"], payload.hex())
                self.assertEqual([d["reason"] for d in first["automation"]["diagnostics"]],
                                 reasons + ["unresolved_owner"])
                self.assertEqual(second["automation"]["cells"][0]["kind"], "terminator")


ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT / "input/M01 無可奈何_score.band"
SNAPSHOT = ROOT / "fixtures/M01_automation_raw.json"


@unittest.skipUnless(PROJECT.exists() and SNAPSHOT.exists(), "local M01 assets absent")
class LocalAutomationTests(unittest.TestCase):
    def test_snapshot_and_labeled_volume_lanes(self):
        report = inspect_project(PROJECT)
        blocks = {r["region_id"]: r for r in report["records"] if r["kind"] == "automation"}
        saved = json.loads(SNAPSHOT.read_text())["blocks"]
        self.assertEqual(set(blocks), {r["sequence_id"] for r in saved})
        total = 0
        for row in saved:
            block = blocks[row["sequence_id"]]
            raw = bytes.fromhex(row["payload_hex"])
            cells = block["automation"]["cells"]
            self.assertEqual(len(cells) * 16, len(raw))
            self.assertEqual(cells[-1]["kind"], "terminator")
            for i, c in enumerate(cells[:-1]):
                start = i * 16
                self.assertEqual(c["kind"], "volume")
                self.assertEqual(c["raw_time"], int.from_bytes(raw[start+6:start+12], "little"))
                self.assertEqual(c["raw_value"], int.from_bytes(raw[start+12:start+16], "little"))
                total += 1
        self.assertEqual(total, 15075)
        self.assertEqual([blocks[i]["track_name"] for i in (32, 88, 108, 148)],
                         ["Flute", "Strings", "Drummer1", "Drummer2"])
        self.assertTrue(set(blocks[108]["automation"]["instrument_region_offsets"]).isdisjoint(
            blocks[148]["automation"]["instrument_region_offsets"]))
        # The labeled Flute lane in WindowImage reaches the floor just before bar 17.
        self.assertTrue(any(c["value"] == 0 and 16.7 < 1 + c["project_tick_candidate"] / 3840 < 16.8
                            for c in blocks[32]["automation"]["cells"][:-1]))
