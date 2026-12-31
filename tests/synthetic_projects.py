"""Build deterministic parser inputs entirely from synthetic GarageBand records."""

import argparse
from pathlib import Path
import plistlib
import struct
from zipfile import ZipFile, ZipInfo

from band2score.parser.automation import TERMINATOR
from band2score.parser.decoder import ATTACK, REGION, SEQUENCE, SOURCE_ORIGIN_TICKS
from band2score.parser.project import MAGIC

BAR = 3840


def _note(pitch, tick, duration):
    pair = bytearray(32)
    pair[:4] = ATTACK
    struct.pack_into("<I", pair, 4, SOURCE_ORIGIN_TICKS + tick)
    pair[11:13] = bytes((88, pitch))
    pair[23] = 0x89
    struct.pack_into("<I", pair, 28, duration)
    return pair


def _record(name, region_id, payload, owner=None, declared=None):
    header = bytearray(54)
    header[:10] = REGION
    struct.pack_into("<I", header, 10, region_id)
    struct.pack_into("<H", header, 52, len(name))
    header.extend(name)
    if owner is not None:
        # Placement fields are addressed backwards from the sequence marker.
        fields = bytearray(314)
        struct.pack_into("<I", fields, -111, owner)
        if name != b"*Automation":
            fields[-188] = 4
            struct.pack_into("<I", fields, -91, BAR)
            struct.pack_into("<I", fields, -255, BAR)
        header.extend(fields)
    sequence = bytearray(36)
    sequence[:6] = SEQUENCE
    struct.pack_into("<I", sequence, 10, region_id)
    struct.pack_into("<I", sequence, 28, len(payload) if declared is None else declared)
    return header + sequence + payload


def sample():
    """Keep the decoder's short, unaligned note at byte offset 95."""
    return MAGIC + _record(b"P", 0, _note(61, 123, 237))


def region(owner, cells, declared=None, region_id=21):
    """Build an automation block, optionally with a mismatched declared length."""
    return _record(b"*Automation", region_id, cells, owner, declared)


def environment(track_id):
    """Associate an instrument owner with the Piano display name."""
    header = bytearray(201)
    header[:10] = bytes.fromhex("69766e450c0014000000")
    struct.pack_into("<I", header, 10, track_id)
    struct.pack_into("<H", header, 194, 5)
    header[196:] = b"Piano"
    return header


def _volume(tick, value):
    # Automation uses absolute 16.16 time and 8.24 volume.
    return (bytes([176, 32]) + ((SOURCE_ORIGIN_TICKS + tick) << 16).to_bytes(6, "little")
            + struct.pack("<II", value << 24, 7 | 64 << 24))


def project(folder, *, drums=True, cached=True, automation=True):
    """Write a package with one silent bar followed by one playable bar."""
    package = folder / "Song.band"
    package.mkdir()
    data = MAGIC + environment(1) + _record(b"Piano", 11, _note(60, 0, BAR), 1)
    if drums:
        data += _record(b"Drummer", 12, _note(33, 0, 240) if cached else b"", 2)
    if automation:
        data += region(1, _volume(BAR, 35) + _volume(BAR + 1920, 95) + TERMINATOR)
    (package / "ProjectData").write_bytes(data)
    (package / "MetaData.plist").write_bytes(plistlib.dumps(
        dict(SongSignatureNumerator=4, SongSignatureDenominator=4)))
    return package


def archive(package):
    """Zip the package in stable order with fixed timestamps."""
    target = package.with_suffix(".band.zip")
    with ZipFile(target, "x") as output:
        for path in sorted(package.iterdir()):
            output.writestr(ZipInfo(f"{package.name}/{path.name}"), path.read_bytes())
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate valid package and ZIP inputs for worker checks.")
    parser.add_argument("folder", type=Path)
    folder = parser.parse_args().folder
    folder.mkdir(parents=True, exist_ok=True)
    archive(project(folder))
