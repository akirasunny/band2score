"""Inspect the marker patterns evidenced in the Phase 0 project."""

import re

from .project import MAGIC

REGION = b"qeSM\x05\x00\x17\x00\x00\x00"
SEQUENCE = b"qSvE\x01\x00"
ATTACK = b"\x90\x00\x00\x00"


class RecordError(ValueError):
    def __init__(self, offset, message):
        super().__init__(message)
        self.offset = offset


def uint(data, at, width, limit):
    if at < 0 or at + width > limit:
        raise RecordError(at, "Truncated integer field")
    return int.from_bytes(data[at:at + width], "little")


def payload_bounds(data, sequence, limit):
    size = uint(data, sequence + 28, 4, limit)
    begin = sequence + 36
    if size % 16 or begin + size > limit:
        raise RecordError(sequence + 28, "Invalid sequence payload length")
    return begin, begin + size


def note_records(data, begin, end, warnings):
    notes = []
    for at in range(begin, end, 16):
        if data[at:at + 4] != ATTACK:
            continue
        if at + 32 > end or data[at + 23] != 0x89:
            warnings.append({"offset": at, "message": "Unpaired candidate attack"})
            continue
        duration = uint(data, at + 28, 4, end)
        pitch = data[at + 12]
        if pitch > 127 or duration == 0:
            warnings.append({"offset": at, "message": "Invalid candidate pitch or duration"})
            continue
        notes.append(dict(offset=at, pitch=pitch, source_tick=uint(data, at + 4, 4, end),
                          velocity_candidate=data[at + 11], duration_ticks=duration))
    return notes


def region_record(data, offset, limit, warnings):
    length = uint(data, offset + 52, 2, limit)
    name_start = offset + 54
    fields = name_start + length
    if not 0 < length < 256 or fields > limit:
        raise RecordError(offset + 52, "Invalid region name length")
    try:
        name = data[name_start:fields].decode()
    except UnicodeDecodeError as error:
        raise RecordError(name_start + error.start, "Invalid UTF-8 region name") from error
    sequence = data.find(SEQUENCE, fields, min(limit, fields + 500))
    if sequence < 0:
        raise RecordError(fields, f"No supported sequence after {name!r}")
    region_id = uint(data, offset + 10, 4, limit)
    sequence_id = uint(data, offset + 44, 4, limit)
    if (region_id != uint(data, sequence + 10, 4, limit)
            or sequence_id != uint(data, sequence + 14, 4, limit)):
        raise RecordError(sequence + 10, f"Sequence references disagree for {name!r}")
    begin, end = payload_bounds(data, sequence, limit)
    record = dict(name=name, offset=offset, region_id=region_id, sequence_id=sequence_id,
                  sequence_offset=sequence, payload_offset=begin, payload_length=end - begin)
    if name == "*Automation":
        record.update(kind="automation", payload_hex=data[begin:end].hex())
    elif "drummer" in name.lower():
        record.update(kind="drummer_candidate", cached_hits=note_records(data, begin, end, warnings))
    elif data[begin:min(begin + 4, end)] == ATTACK:
        record.update(kind="pitched", notes=note_records(data, begin, end, warnings))
    else:
        record.update(kind="unsupported")
    if record["kind"] in ("pitched", "drummer_candidate"):
        record["metadata_hex"] = data[fields:sequence].hex()
        if sequence - 311 >= fields:
            record["playback_flag_candidate"] = data[sequence - 188]
            record["timing_candidates"] = {
                key: uint(data, sequence - delta, 4, sequence)
                for key, delta in (("start_ticks", 91), ("length_ticks", 255), ("source_offset_ticks", 311))
            }
    return record


def attach_loop_spans(data, records):
    loops = {r["region_id"]: r for r in records
             if r["kind"] == "pitched" and r.get("playback_flag_candidate") in (22, 23)}
    if not loops:
        return
    # The arrangement sequence (owner 4) stores region references in 16-byte cells.
    spans = {}
    for match in re.finditer(SEQUENCE + bytes.fromhex("1700000004000000"), data):
        try:
            begin, end = payload_bounds(data, match.start(), len(data))
        except RecordError:
            continue
        for at in range(begin, end - 47, 16):
            if (data[at:at + 4] != b" \0\0\0" or data[at + 13] not in (22, 23)
                    or data[at + 23] != 0x89 or data[at + 39] != 0x88):
                continue
            region_id = uint(data, at + 32, 4, end)
            record = loops.get(region_id)
            if record is None or uint(data, at + 8, 4, end) not in (0, region_id):
                continue
            timing = record["timing_candidates"]
            # This sequence's clock starts nine 4/4 bars before project tick zero.
            if uint(data, at + 4, 4, end) != timing["start_ticks"] + 34560:
                continue
            spans.setdefault(region_id, []).append(uint(data, at + 28, 4, end))
    for region_id, lengths in spans.items():
        if len(lengths) == 1 and 0 < lengths[0] < 0x3fffffff:
            loops[region_id]["loop_playback_length_ticks"] = lengths[0]


def decode(data):
    if not data.startswith(MAGIC):
        raise ValueError("Unsupported ProjectData signature at offset 0")
    offsets = [match.start() for match in re.finditer(REGION, data)]
    warnings = []
    records = []
    for start, limit in zip(offsets, offsets[1:] + [len(data)]):
        try:
            records.append(region_record(data, start, limit, warnings))
        except RecordError as error:
            warnings.append(dict(offset=error.offset, region_offset=start, message=str(error)))
    if not offsets:
        warnings.append(dict(offset=4, message="No supported region markers"))
    attach_loop_spans(data, records)
    tracks = {}
    counts = dict(pitched=0, automation=0, drummer_candidate=0, unsupported=0)
    for record in records:
        counts[record["kind"]] += 1
        if record["kind"] in ("pitched", "drummer_candidate"):
            tracks.setdefault(record["name"], []).append(record["offset"])
    return dict(records=records, track_name_candidates=tracks, counts={
        **counts, "region_markers": len(offsets),
        "cached_percussion_hits": sum(len(r.get("cached_hits", [])) for r in records),
        "pitched_notes": sum(len(record.get("notes", [])) for record in records),
    }, metadata_candidates={"ticks_per_quarter": 960, "source_origin_ticks": 38400,
                            "tempo_sequence_offsets": [m.start() for m in re.finditer(SEQUENCE + b"\x03", data)]},
                warnings=warnings)
