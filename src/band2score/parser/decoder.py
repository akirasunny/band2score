"""Inspect the marker patterns evidenced in the Phase 0 project."""

import re

from .automation import TERMINATOR, inspect_cells
from .project import MAGIC

REGION = b"qeSM\x05\x00\x17\x00\x00\x00"
SEQUENCE = b"qSvE\x01\x00"
ATTACK = b"\x90\x00\x00\x00"
SOURCE_ORIGIN_TICKS = 38400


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
    region_id = uint(data, offset + 10, 4, limit)
    sequence_id = uint(data, offset + 44, 4, limit)
    candidates = [match.start() for match in re.finditer(SEQUENCE, data[fields:limit])]
    sequence = next((fields + candidate for candidate in candidates
                     if fields + candidate + 18 <= limit
                     and region_id == int.from_bytes(data[fields + candidate + 10:fields + candidate + 14], "little")
                     and sequence_id == int.from_bytes(data[fields + candidate + 14:fields + candidate + 18], "little")), None)
    if sequence is None:
        if candidates:
            sequence = fields + candidates[0]
            raise RecordError(sequence + 10, f"Sequence references disagree for {name!r}")
        raise RecordError(fields, f"No supported sequence after {name!r}")
    if name == "*Automation":
        declared = uint(data, sequence + 28, 4, limit)
        begin = sequence + 36
        if begin > limit:
            raise RecordError(sequence, "Truncated automation sequence header")
        end = min(begin + declared, limit)
    else:
        begin, end = payload_bounds(data, sequence, limit)
    record = dict(name=name, offset=offset, region_id=region_id, sequence_id=sequence_id,
                  sequence_offset=sequence, payload_offset=begin, payload_length=end - begin)
    if name == "*Automation":
        record.update(kind="automation", payload_hex=data[begin:end].hex(),
                      automation=inspect_cells(data, begin, end, SOURCE_ORIGIN_TICKS, declared))
    elif "drummer" in name.lower():
        record.update(kind="drummer_candidate", cached_hits=note_records(data, begin, end, warnings))
    elif data[begin:min(begin + 4, end)] == ATTACK:
        record.update(kind="pitched", notes=note_records(data, begin, end, warnings))
    else:
        record.update(kind="unsupported")
    # Version 2 has a five-byte shorter suffix after the placement fields.
    if data[offset + 4] == 2:
        record["region_version"] = 2
    timing_anchor = sequence + (5 if record.get("region_version") == 2 else 0)
    if record["kind"] in ("pitched", "drummer_candidate"):
        record["metadata_hex"] = data[fields:sequence].hex()
        if timing_anchor - 311 >= fields:
            record["playback_flag_candidate"] = data[timing_anchor - 188]
            record["timing_candidates"] = {
                key: uint(data, timing_anchor - delta, 4, sequence)
                for key, delta in (("start_ticks", 91), ("length_ticks", 255), ("source_offset_ticks", 311))
            }
    if record["kind"] in ("automation", "drummer_candidate") and timing_anchor - 111 >= fields:
        record["owner_id_candidate"] = uint(data, timing_anchor - 111, 4, sequence)
    return record


def classify_structural_sequences(data, records):
    by_id = {}
    for record in records:
        by_id.setdefault(record["region_id"], []).append(record["kind"])

    for record in records:
        if record["kind"] != "unsupported":
            continue
        begin = record["payload_offset"]
        end = begin + record["payload_length"]
        if data[begin:end] == TERMINATOR:
            record["kind"] = "empty_sequence"
            continue

        # Arrangement and automation directories list child regions in five-cell entries.
        allowed = {4: ("pitched", "drummer_candidate"), 8: ("automation",)}.get(record["region_id"])
        size = end - begin - len(TERMINATOR)
        if not allowed or size <= 0 or size % 80 or data[end-16:end] != TERMINATOR:
            continue
        for at in range(begin, end - 16, 80):
            children = by_id.get(uint(data, at + 32, 4, end), [])
            if (data[at:at+4] != b"\x20\0\0\0"
                    or data[at+23:at+72:16] != bytes.fromhex("89888a88")
                    or len(children) != 1 or children[0] not in allowed):
                break
        else:
            record["kind"] = "region_directory"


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


def attach_track_names(data, records):
    # The instrument environment object and the region header reference the same
    # track ID. Region labels are independently editable in GarageBand.
    names = {}
    environment_offsets = {}
    marker = b"ivnE" + bytes.fromhex("0c0014000000")
    for match in re.finditer(marker, data):
        at = match.start()
        if at + 196 > len(data):
            continue
        length = uint(data, at + 194, 2, len(data))
        if not length or at + 196 + length > len(data):
            continue
        try:
            name = data[at + 196:at + 196 + length].decode()
        except UnicodeDecodeError:
            continue
        track_id = uint(data, at + 10, 4, len(data))
        names[track_id] = name
        environment_offsets.setdefault(track_id, []).append(at)

    pitched = [r for r in records if r["kind"] == "pitched"]
    owners = {}
    for r in pitched:
        if "timing_candidates" in r:
            owner_delta = 106 if r.get("region_version") == 2 else 111
            track_id = uint(data, r["sequence_offset"] - owner_delta, 4, len(data))
            if track_id in names:
                r.update(track_id=track_id, track_name=names[track_id])
        owners.setdefault(r.get("track_name", r["name"]), set()).add(r.get("track_id"))
    # JSON part maps and staff overrides use unique string keys. Keep the
    # display name separately so two identically named parts retain their labels.
    used = set(owners)
    keys = {}
    for r in pitched:
        name = r.get("track_name", r["name"])
        track_id = r.get("track_id")
        if len(owners[name]) > 1 and track_id is not None:
            if track_id not in keys:
                key = f"{name} [track {track_id}]"
                while key in used:
                    key += "_"
                used.add(key)
                keys[track_id] = key
            r["track_key"] = keys[track_id]
        else:
            r["track_key"] = name

    automation = [r for r in records if r["kind"] == "automation"]
    if not automation:
        return
    # Region labels can be shared by distinct drum owners. Link by full header ID.
    region_offsets = {}
    for r in records:
        owner = r.get("track_id", r.get("owner_id_candidate"))
        if r["kind"] in ("pitched", "drummer_candidate") and owner is not None:
            region_offsets.setdefault(owner, []).append(r["offset"])
    for r in automation:
        owner = r.get("owner_id_candidate")
        matches = environment_offsets.get(owner, [])
        lane = r["automation"]
        lane["environment_offsets"] = matches
        lane["instrument_region_offsets"] = region_offsets.get(owner, [])
        if len(matches) == 1:
            r.update(track_id=owner, track_name=names[owner])
        else:
            reason = "ambiguous_owner" if matches else "unresolved_owner"
            lane["diagnostics"].append(dict(offset=r["offset"], reason=reason))


def decode(data):
    if not data.startswith(MAGIC):
        raise ValueError("Unsupported ProjectData signature at offset 0")
    offsets = [match.start() for match in re.finditer(b"qeSM[\x02\x05]" + REGION[5:], data)]
    warnings = []
    records = []
    for start, limit in zip(offsets, offsets[1:] + [len(data)]):
        try:
            records.append(region_record(data, start, limit, warnings))
        except RecordError as error:
            warnings.append(dict(offset=error.offset, region_offset=start, message=str(error)))
    if not offsets:
        warnings.append(dict(offset=4, message="No supported region markers"))
    classify_structural_sequences(data, records)
    attach_loop_spans(data, records)
    attach_track_names(data, records)
    tracks = {}
    counts = dict(pitched=0, automation=0, drummer_candidate=0, unsupported=0)
    for record in records:
        kind = record["kind"]
        counts[kind] = counts.get(kind, 0) + 1
        if record["kind"] in ("pitched", "drummer_candidate"):
            tracks.setdefault(record.get("track_key", record["name"]), []).append(record["offset"])
    return dict(records=records, track_name_candidates=tracks, counts={
        **counts, "region_markers": len(offsets),
        "cached_percussion_hits": sum(len(r.get("cached_hits", [])) for r in records),
        "pitched_notes": sum(len(record.get("notes", [])) for record in records),
    }, metadata_candidates={"ticks_per_quarter": 960, "source_origin_ticks": SOURCE_ORIGIN_TICKS,
                            "tempo_sequence_offsets": [m.start() for m in re.finditer(SEQUENCE + b"\x03", data)]},
                warnings=warnings)
