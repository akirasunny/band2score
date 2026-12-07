"""Choose local rhythmic grids without losing source attacks or raw timing."""

from collections import defaultdict
from operator import itemgetter


def nearest(tick, step):
    return ((2 * tick + step) // (2 * step)) * step


def identity(event):
    return (event["region_offset"], event["iteration"], event["note_offset"])


def boundary_fragments(timeline, tolerance):
    """Identify vanishing region tails corroborated by the next region's opening attack."""
    regions = {r["offset"]: r for r in timeline["regions"]}
    openings = defaultdict(set)
    for event in timeline["events"]:
        region = regions[event["region_offset"]]
        if event["onset_tick"] == region["start_ticks"]:
            openings[event["track_name_candidate"], event["onset_tick"]].add(region["offset"])
    clipped = {identity(d) for d in timeline["diagnostics"]
               if d["reason"] == "clipped" and d["removed_end_ticks"] > 0}
    suppressed = set()
    for event in timeline["events"]:
        region = regions[event["region_offset"]]
        end = event["end_tick"]
        if (identity(event) in clipped and end == region["start_ticks"] + region["length_ticks"]
                and end - event["onset_tick"] <= tolerance // 4
                and event["source_duration_ticks"] >= 4 * tolerance
                and openings[event["track_name_candidate"], end] - {region["offset"]}):
            suppressed.add(identity(event))
    return suppressed


def triplet_candidates(events, step, binary_step, fine_step, tolerance):
    """Require all three distinct slots and a better onset fit than the binary grid."""
    groups = defaultdict(list)
    for event in events:
        tick = event["onset_tick"]
        slot = nearest(tick, step)
        duration = event["end_tick"] - tick
        if abs(slot - tick) <= tolerance and duration <= step + tolerance:
            groups[slot // (3 * step)].append(event)
    candidates = {}
    for group, members in groups.items():
        ticks = {e["onset_tick"] for e in members}
        if len({nearest(t, step) for t in ticks}) != 3:
            continue
        # Weight attacks four times as strongly as gate lengths. Count a chord's
        # onset once and cap release errors so articulation cannot dominate.
        def cost(grid, complexity):
            attacks = sum(abs(t - nearest(t, grid)) for t in ticks)
            releases = sum(min(tolerance, abs(e["end_tick"] - nearest(e["end_tick"], grid))) for e in members)
            return 4 * attacks + len(ticks) * (complexity + releases // len(members))

        if cost(step, tolerance) >= min(cost(binary_step, 0), cost(fine_step, tolerance)):
            continue
        for event in members:
            candidates[identity(event)] = group * 3 * step
    return candidates


def binary_grid(start, end, default, quarter, tolerance):
    # Try the configured grid first, including a simpler eighth if both endpoints fit.
    steps = [quarter // 2, default]
    steps.extend(step for step in (quarter // 4, quarter // 8) if step < default)
    for step in steps:
        limit = min(tolerance, step // 4)
        a, b = nearest(start, step), nearest(end, step)
        if b > a and max(abs(a - start), abs(b - end)) <= limit:
            return step
    return default


def normalize_event(event, step, group, tolerance):
    start, end = event["onset_tick"], event["end_tick"]
    limit = min(tolerance, step // 4)
    onset = nearest(start, step)
    release = nearest(end, step)
    if abs(onset - start) > limit:
        onset = start
    if abs(release - end) > limit:
        release = end
    # Preserve the gate of a short articulation; snapping must never consume it.
    if release <= onset or end - start < step * 3 // 4:
        release = onset + end - start
    tuplet = None
    if group is not None:
        tuplet = dict(actual=3, normal=2, group_start_tick=group, slot=(onset - group) // step)
    return dict(event, original_onset_tick=start, original_end_tick=end, onset_tick=onset, end_tick=release,
                grid_ticks=step, tuplet=tuplet)


def normalize(timeline, grid="1/16"):
    denominator = {"1/8": 8, "1/16": 16, "1/32": 32}[grid]
    quarter = timeline["ticks_per_quarter_candidate"]
    if quarter <= 0 or quarter % 24:
        raise ValueError("Rhythm grids require integer eighth, sixteenth and triplet subdivisions")
    default = quarter * 4 // denominator
    tolerance = quarter // 32
    suppressed = boundary_fragments(timeline, tolerance)
    diagnostics = []
    tracks = defaultdict(list)
    for event in timeline["events"]:
        if identity(event) in suppressed:
            diagnostics.append(dict(reason="clipped_region_tail_at_next_attack", event=event))
        else:
            tracks[event["track_name_candidate"]].append(event)

    regions = {r["offset"]: r for r in timeline["regions"]}
    normalized = []
    for events in tracks.values():
        grids = {}
        for step in (quarter // 3, quarter // 6):
            for key, group in triplet_candidates(events, step, min(default, quarter // 4), quarter // 8, tolerance).items():
                grids[key] = step, group
        collisions = defaultdict(list)
        for event in events:
            key = identity(event)
            if key in grids:
                step, group = grids[key]
            else:
                group = None
                step = binary_grid(event["onset_tick"], event["end_tick"], default, quarter, tolerance)
            item = normalize_event(event, step, group, tolerance)
            region = regions[event["region_offset"]]
            if item["onset_tick"] < region["start_ticks"] or item["end_tick"] > region["start_ticks"] + region["length_ticks"]:
                item.update(onset_tick=event["onset_tick"], end_tick=event["end_tick"], tuplet=None)
                diagnostics.append(dict(reason="region_boundary_preserved", occurrence=key))
            collisions[item["onset_tick"], item["pitch"]].append(item)
            normalized.append(item)
        for members in collisions.values():
            if len(members) < 2:
                continue
            diagnostics.append(dict(reason="same_pitch_grid_collision", occurrences=[identity(e) for e in members]))
            if len({e["original_onset_tick"] for e in members}) > 1:
                for e in members:
                    e.update(onset_tick=e["original_onset_tick"], end_tick=e["original_end_tick"], tuplet=None)
    for event in normalized:
        event["onset_delta_ticks"] = event["onset_tick"] - event["original_onset_tick"]
        event["end_delta_ticks"] = event["end_tick"] - event["original_end_tick"]
        if event["onset_tick"] % event["grid_ticks"] or event["end_tick"] % event["grid_ticks"]:
            diagnostics.append(dict(reason="off_grid_timing_preserved", occurrence=identity(event)))
    normalized.sort(key=itemgetter("onset_tick", "region_offset", "iteration", "note_offset"))
    return dict(timeline, format="band2score.rhythm.v1", events=normalized, default_grid=grid,
                tolerance_ticks=tolerance, rhythm_diagnostics=diagnostics)
