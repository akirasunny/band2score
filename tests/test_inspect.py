import io
import json
from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from band2score.cli import inspect_project, main
from band2score.parser.decoder import ATTACK, REGION, SEQUENCE, decode
from band2score.parser.project import MAGIC

ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT / "input/M01 無可奈何_score.band"
SNAPSHOT = ROOT / "fixtures/wukenahe_parser.json"
AUTOMATION = ROOT / "fixtures/M01_automation_raw.json"


def sample():
    region = bytearray(55)
    region[:len(REGION)] = REGION
    region[52:55] = b"\x01\x00P"
    sequence = bytearray(36)
    sequence[:len(SEQUENCE)] = SEQUENCE
    sequence[28] = 32
    pair = bytearray(32)
    pair[:4] = ATTACK
    struct.pack_into("<I", pair, 4, 38523)
    pair[11:13] = bytes((88, 61))
    pair[23] = 0x89
    struct.pack_into("<I", pair, 28, 237)
    return MAGIC + region + sequence + pair


class DecoderTests(unittest.TestCase):
    def test_unaligned_note_and_short_metadata(self):
        report = decode(sample())
        record, = report["records"]
        self.assertEqual(record["notes"], [dict(offset=95, pitch=61, velocity_candidate=88,
                                                source_tick=38523, duration_ticks=237)])
        self.assertNotIn("timing_candidates", record)
        self.assertEqual(report["warnings"], [])

    def test_truncated_fields_and_bad_reference(self):
        for size, offset in ((16, 56), (58, 56), (69, 69), (80, 87), (126, 87)):
            with self.subTest(size=size):
                self.assertEqual(decode(sample()[:size])["warnings"][0]["offset"], offset)
        data = bytearray(sample())
        data[69] = 2
        self.assertIn("references disagree", decode(data)["warnings"][0]["message"])

    def test_truncated_attack(self):
        data = bytearray(sample()[:-16])
        data[87] = 16
        self.assertEqual(decode(data)["warnings"][0]["offset"], 95)

    def test_sequence_search_stays_in_region_and_matches_references(self):
        data = bytearray(sample()[:59])
        decoy = bytearray(sample()[59:95])
        decoy[10] = 2
        data.extend(decoy)
        data.extend(b"\0" * 600)
        data.extend(sample()[59:])

        record, = decode(data)["records"]
        self.assertEqual(record["sequence_offset"], 695)
        self.assertEqual(record["notes"][0]["pitch"], 61)


class ProjectTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.project = self.root / "example.band"
        self.project.mkdir()

    def archive(self, members):
        path = self.root / "example.band.zip"
        with ZipFile(path, "w") as archive:
            for name, data in members:
                archive.writestr(name, data)
        return path

    def test_package_zip_and_cli(self):
        data = sample()
        (self.project / "ProjectData").write_bytes(data)
        archive = self.archive([("example.band/ProjectData", data)])
        with redirect_stdout(io.StringIO()) as stream:
            self.assertEqual(main(["inspect", str(self.project)]), 0)
        output = self.root / "output" / "nested" / "result.json"
        self.assertEqual(main(["inspect", str(archive), "-o", str(output)]), 0)
        self.assertEqual(stream.getvalue(), output.read_text())
        self.assertEqual(json.loads(stream.getvalue())["sha256"], sha256(data).hexdigest())
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            main(["inspect", str(self.project), "-o", str(self.project / "report.json")])
        self.assertFalse((self.project / "report.json").exists())

    def test_candidate_selection(self):
        with self.assertRaisesRegex(ValueError, "found \\[\\]"):
            inspect_project(self.project)
        other = self.project / "Alternatives/001/ProjectData"
        other.parent.mkdir(parents=True)
        other.write_bytes(sample())
        root = self.project / "projectData"
        root.write_bytes(b"<?xml")
        self.assertEqual(inspect_project(self.project)["selected"], "Alternatives/001/ProjectData")
        root.write_bytes(sample())
        with self.assertRaisesRegex(ValueError, "Expected one"):
            inspect_project(self.project)
        with self.assertRaisesRegex(ValueError, "multiple project roots"):
            inspect_project(self.archive([("a.band/ProjectData", sample()), ("b.band/ProjectData", sample())]))

    def test_invalid_archive(self):
        path = self.root / "bad.zip"
        path.write_bytes(b"broken")
        with redirect_stderr(io.StringIO()) as err, self.assertRaises(SystemExit):
            main(["inspect", str(path)])
        self.assertIn("zip", err.getvalue().lower())

    def test_unsafe_archive_members(self):
        for name in ("../outside", "/absolute", "C:/outside", "a\\b"):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "Unsafe ZIP"):
                inspect_project(self.archive([("ProjectData", sample()), (name, b"")]))


@unittest.skipUnless(PROJECT.exists() and SNAPSHOT.exists() and AUTOMATION.exists(), "local baseline assets absent")
class LocalBaseline(unittest.TestCase):
    def test_records_payloads_and_archive_parity(self):
        report = inspect_project(PROJECT)
        self.assertEqual(report, inspect_project(PROJECT))
        selected = report["selected"]
        data = (PROJECT / selected).read_bytes()
        with TemporaryDirectory() as temp:
            path = Path(temp) / "project.zip"
            with ZipFile(path, "w") as archive:
                for file in PROJECT.rglob("*"):
                    if file.is_file():
                        archive.write(file, file.relative_to(PROJECT.parent))
            self.assertEqual(report, inspect_project(path))
        reference = json.loads(SNAPSHOT.read_text())
        pitched = [r for r in report["records"] if r["kind"] == "pitched"]
        self.assertEqual(report["counts"]["pitched_notes"], 1598)
        self.assertEqual(len(pitched), 27)
        for current, saved in zip(pitched, reference["regions"], strict=True):
            self.assertEqual((current["region_id"], current["name"]), (saved["region_id"], saved["name"]))
            for event, old in zip(current["notes"], saved["notes"], strict=True):
                self.assertEqual({k: v for k, v in event.items() if k != "offset"},
                                 {k: v for k, v in old.items() if k != "offset"})
        blocks = [r for r in report["records"] if r["kind"] == "automation"]
        self.assertEqual(len(blocks), 16)
        for block, saved in zip(blocks, json.loads(AUTOMATION.read_text())["blocks"], strict=True):
            start = block["payload_offset"]
            length = block["payload_length"]
            self.assertEqual(data[start:start + length].hex(), block["payload_hex"])
            self.assertEqual(data[start-4:start-4 + length].hex(), saved["payload_hex"])


class TrackIdentityTests(unittest.TestCase):
    def test_same_named_tracks_and_renamed_regions_keep_source_membership(self):
        from band2score.parser.decoder import attach_track_names

        data = bytearray(1200)
        records = []
        for at, track_id in ((0, 96), (220, 148)):
            data[at:at+10] = b"ivnE" + bytes.fromhex("0c0014000000")
            struct.pack_into("<I", data, at+10, track_id)
            struct.pack_into("<H", data, at+194, 5)
            data[at+196:at+201] = b"Piano"
        for seq, track_id, label in ((650, 96, "Intro"), (850, 148, "Intro"), (1050, 96, "Verse")):
            struct.pack_into("<I", data, seq-111, track_id)
            records.append(dict(kind="pitched", timing_candidates={}, sequence_offset=seq, name=label))
        attach_track_names(data, records)
        first, second, third = records
        self.assertEqual(first["track_key"], third["track_key"])
        self.assertNotEqual(first["track_key"], second["track_key"])
        self.assertEqual([r["track_name"] for r in records], ["Piano"] * 3)
