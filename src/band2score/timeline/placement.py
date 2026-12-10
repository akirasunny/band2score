"""Place source-note intervals in half-open region playback windows."""

from dataclasses import asdict, dataclass
from operator import itemgetter

from .automation import volume_timeline
from .percussion import percussion_timeline
from .metadata import apply_metadata


@dataclass(frozen=True)
class Region:
    offset: int
    region_id: int
    track_name_candidate: str
    sequence_offset: int
    sequence_id: int
    start_ticks: int
    length_ticks: int
    source_offset_ticks: int
    # With an explicit period, repeat the source window beginning at source_offset_ticks.
    loop_period_ticks: int | None = None
    track_id: int | None = None
    track_name: str | None = None


def place_region(region, sources, origin):
    """Return placed events and diagnostics. Source keys are byte offsets within one project."""
    notes = sources.get(region.sequence_offset)
    context = dict(region_offset=region.offset, sequence_offset=region.sequence_offset)
    if notes is None:
        return [], [{**context, "reason": "unresolved_source"}]
    period = region.loop_period_ticks
    if region.length_ticks < 0 or (period is not None and period <= 0):
        raise ValueError("Region length must be nonnegative and loop period must be positive")

    source_start = origin + region.source_offset_ticks
    events = []
    diagnostics = []
    # Inspect even an empty window once so every omitted note has a diagnostic.
    repeats = max(1, (region.length_ticks + period - 1) // period) if period else 1
    for iteration in range(repeats):
        elapsed = iteration * (period or 0)
        window = region.length_ticks - elapsed
        if period is not None:
            window = min(window, period)
        for note in notes:
            raw_start = note["source_tick"]
            raw_end = raw_start + note["duration_ticks"]
            start = max(raw_start, source_start)
            end = min(raw_end, source_start + window)
            identity = {**context, "note_offset": note["offset"], "iteration": iteration}
            if end <= start:
                diagnostics.append({**identity, "reason": "outside_playback_window"})
                continue
            onset = region.start_ticks + elapsed + start - source_start
            events.append({**identity, "track_id": region.track_id, "track_name_candidate": region.track_name_candidate,
                           "source_tick": raw_start, "source_duration_ticks": note["duration_ticks"],
                           "pitch": note["pitch"], "velocity_candidate": note["velocity_candidate"],
                           "onset_tick": onset, "end_tick": onset + end - start})
            if start != raw_start or end != raw_end:
                diagnostics.append({**identity, "reason": "clipped",
                                    "removed_start_ticks": start - raw_start,
                                    "removed_end_ticks": raw_end - end})
    return events, diagnostics


def build_timeline(report, *, overrides=None, start_measure=None, auto_crop=False):
    clock = report["metadata_candidates"]
    sources = {}
    regions = []
    diagnostics = []
    for record in report["records"]:
        if record["kind"] != "pitched":
            continue
        timing = record.get("timing_candidates")
        flag = record.get("playback_flag_candidate")
        if timing is None:
            reason = "missing_region_timing"
        elif flag in (22, 23) and (not record.get("loop_playback_length_ticks")
                                   or not timing["length_ticks"]):
            reason = "unresolved_loop_period"
        # Within one cycle a trimmed loop uses the same source window as a
        # trimmed ordinary region. A later wrap needs a verified restart point.
        elif (flag in (22, 23) and timing["source_offset_ticks"]
              and record["loop_playback_length_ticks"] > timing["length_ticks"]):
            reason = "unresolved_trimmed_loop_restart"
        elif flag not in (4, 5, 22, 23):
            reason = "unsupported_playback_flag"
        else:
            if flag in (22, 23):
                timing = dict(timing, loop_period_ticks=timing["length_ticks"],
                              length_ticks=record["loop_playback_length_ticks"])
            sources[record["sequence_offset"]] = record["notes"]
            regions.append(Region(record["offset"], record["region_id"], record.get("track_key", record["name"]),
                                  record["sequence_offset"], record["sequence_id"], track_id=record.get("track_id"),
                                  track_name=record.get("track_name"), **timing))
            continue
        diagnostics.append(dict(region_offset=record["offset"], sequence_offset=record["sequence_offset"],
                                track_name_candidate=record.get("name"), region_id=record.get("region_id"),
                                timing_candidates=timing,
                                reason=reason, playback_flag_candidate=flag,
                                unplaced_note_offsets=[note["offset"] for note in record["notes"]]))

    events = []
    for region in regions:
        placed, changes = place_region(region, sources, clock["source_origin_ticks"])
        events.extend(placed)
        diagnostics.extend(changes)
    events.sort(key=itemgetter("onset_tick", "region_offset", "iteration", "note_offset"))
    timeline = dict(format="band2score.timeline.v1", sha256=report["sha256"], selected=report["selected"],
                ticks_per_quarter_candidate=clock["ticks_per_quarter"],
                source_origin_ticks_candidate=clock["source_origin_ticks"],
                regions=[asdict(region) for region in regions], events=events,
                diagnostics=diagnostics, inspection_warnings=report["warnings"])
    timeline["percussion"] = percussion_timeline(report["records"], clock)
    timeline = apply_metadata(timeline, report, [] if overrides is None else overrides, start_measure, auto_crop)
    cut = timeline.get("crop", {}).get("original_start_tick", 0)
    timeline["automation"] = volume_timeline(report["records"], cut)
    return timeline
