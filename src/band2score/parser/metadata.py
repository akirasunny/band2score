"""Source-backed tempo lanes and named fields from the selected alternative."""

import plistlib
from xml.parsers.expat import ExpatError

from .decoder import payload_bounds, RecordError, uint


def project_metadata(data, clock, plist_name, plist_data):
    events = []
    diagnostics = []
    lanes = []
    if plist_data is not None:
        try:
            fields = plistlib.loads(plist_data)
        except (ValueError, plistlib.InvalidFileException, ExpatError, OverflowError):
            fields = None
        if isinstance(fields, dict):
            source = dict(source="package_summary", path=plist_name, tick=0)
            beats = fields.get("SongSignatureNumerator")
            unit = fields.get("SongSignatureDenominator")
            if type(beats) is int and beats > 0 and type(unit) is int and unit > 0 and not unit & (unit - 1):
                events.append(dict(source, kind="meter", beats=beats, beat_type=unit))
            tonic = fields.get("SongKey")
            mode = fields.get("SongGenderKey")
            if isinstance(tonic, str) and tonic and mode in ("major", "minor"):
                events.append(dict(source, kind="key", tonic=tonic, mode=mode))
        else:
            diagnostics.append(dict(reason="invalid_metadata_plist", path=plist_name))

    sequence_offsets = clock["tempo_sequence_offsets"]
    single_lane = len(sequence_offsets) == 1
    for q in sequence_offsets:
        active = []
        flags = []
        try:
            begin, end = payload_bounds(data, q, len(data))
            for at in range(begin, end, 16):
                if data[at:at + 4] != b"\x60\0\0\0":
                    continue
                flag = data[at + 15]
                flags.append(flag)
                if flag == 1 or (single_lane and flag in (0x00, 0x40)):
                    value = uint(data, at + 16, 4, end)
                    bpm = (value + 5000) // 10000
                    if bpm == 0:
                        raise RecordError(at + 16, "Tempo rounds to zero BPM")
                    active.append(dict(kind="tempo", tick=uint(data, at + 4, 4, end) - clock["source_origin_ticks"],
                                       bpm=bpm, raw_bpm_ten_thousandths=value, offset=at,
                                       sequence_offset=q, source="project_data"))
        except RecordError as error:
            diagnostics.append(dict(reason="invalid_tempo_sequence", offset=error.offset, sequence_offset=q))
            continue
        lanes.append(dict(offset=q, flags=flags, events=active))

    # M01 has an all-0x01 lane plus shadow lanes. M12 uses a single
    # 0x00/0x40 lane for both discrete marks and intermediate ramp points.
    candidates = []
    for lane in lanes:
        flags = set(lane["flags"])
        if lane["events"] and (flags == {1} or (single_lane and 0 in flags and flags <= {0, 0x40})):
            candidates.append(lane)
    if len(candidates) == 1 and len(lanes) == len(clock["tempo_sequence_offsets"]):
        values = candidates[0]["events"]
        if len({e["tick"] for e in values}) == len(values):
            events.extend(values)
        else:
            diagnostics.append(dict(reason="conflicting_tempo_positions", offset=candidates[0]["offset"]))
    elif lanes:
        diagnostics.append(dict(reason="unresolved_tempo_lane", offsets=[lane["offset"] for lane in lanes]))
    known = {event["kind"] for event in events}
    for kind in ("tempo", "meter", "key"):
        if kind not in known:
            diagnostics.append(dict(reason="missing_metadata", kind=kind))
    return dict(events=events, diagnostics=diagnostics, tempo_lanes=lanes)
