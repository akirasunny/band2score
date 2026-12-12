"""Assign volume directions to a part using the owners of its sounding notes."""

from bisect import bisect_right
from collections import Counter, defaultdict
from itertools import groupby, pairwise
from operator import itemgetter

from .dynamics import DynamicsSettings, interpret_track, merged_intervals, written_hit_intervals


def owner_passages(intervals, diagnostics):
    """Group successive intervals of one owner, breaking at ambiguous overlaps."""
    changes = defaultdict(Counter)
    for owner, spans in intervals.items():
        for start, end in merged_intervals(spans):
            changes[start][owner] += 1
            changes[end][owner] -= 1
    active = Counter()
    passages = []
    for start, end in pairwise(sorted(changes)):
        active.update(changes[start])
        active = +active
        if not active:
            continue
        owner = next(iter(active)) if len(active) == 1 else None
        if owner is None:
            reason = "ambiguous_part_owner" if len(active) > 1 else "unresolved_part_owner"
            diagnostics.append(dict(reason=reason, tick=start, end_tick=end,
                                    track_ids=sorted(active, key=lambda value: -1 if value is None else value)))
        if passages and owner == passages[-1][0]:
            passages[-1][1].append((start, end))
        else:
            passages.append((owner, [(start, end)]))
    return passages


def assign_directions(part, name, intervals, curves, timeline, bars, selected=()):
    directions = []
    diagnostics = []
    if not bars or not curves.keys() & intervals.keys():
        part["dynamics_directions"] = []
        return diagnostics
    meters = sorted((e for e in timeline["metadata"] if e["kind"] == "meter"), key=itemgetter("tick"))
    cut = (timeline.get("crop") or {}).get("original_start_tick", 0)
    quarter = timeline["ticks_per_quarter_candidate"]
    for owner, spans in owner_passages(intervals, diagnostics):
        if owner not in curves:
            continue
        track = interpret_track(curves[owner], spans, quarter, meters, cut, DynamicsSettings(),
                                pitched="instruments" not in part)
        for event in track["events"]:
            if event["tick"] < bars[0]["start_tick"] or event.get("end_tick", event["tick"]) > bars[-1]["end_tick"]:
                diagnostics.append(dict(reason="direction_outside_part", track_id=owner, event=event))
                continue
            common = dict(track_id=owner, staff=1, placement="below", source_offsets=event["source_offsets"])
            if event["kind"] == "dynamic":
                directions.append(dict(common, kind="dynamic", level=event["level"], tick=event["tick"]))
            else:
                pair = f'{name}/{owner}/{event["original_tick"]}/{event["original_end_tick"]}'
                wedge = dict(common, pair_id=pair, start_tick=event["tick"], end_tick=event["end_tick"])
                directions.append(dict(wedge, kind="start", direction=event["direction"], tick=event["tick"]))
                directions.append(dict(wedge, kind="stop", tick=event["end_tick"]))

    order = {"stop": 0, "dynamic": 1, "start": 2}
    directions.sort(key=lambda d: (d["tick"], order[d["kind"]]))
    result = []
    starts = [b["start_tick"] for b in bars]
    last_level = None
    for tick, events in groupby(directions, key=itemgetter("tick")):
        bar = bars[bisect_right(starts, tick) - 1]
        events = list(events)
        # At an owner handoff, the entering owner's level takes effect.
        levels = [e for e in events if e["kind"] == "dynamic"]
        for e in events:
            if e["kind"] == "dynamic":
                if e is not levels[-1] or e["level"] == last_level:
                    continue
                last_level = e["level"]
            if selected and bar["number"] not in selected:
                continue
            result.append(dict(e, original_tick=cut + tick, measure=bar["number"],
                               offset_ticks=tick - bar["start_tick"]))
    part["dynamics_directions"] = result
    return diagnostics


def arrange_percussion_directions(timeline, parts, selected=()):
    curves = {c["track_id"]: c for c in timeline.get("automation", {}).get("curves", [])}
    owners = {h["note_offset"]: h.get("track_id") for h in timeline["percussion"]["events"]}
    diagnostics = []
    for name, part in parts.items():
        intervals = defaultdict(list)
        voices = part["staves"][0]["voices"]
        bars = voices[0]["measures"]
        for owner, span in written_hit_intervals(part, owners):
            intervals[owner].append(span)
        issues = assign_directions(part, name, intervals, curves, timeline, bars, selected)
        diagnostics.extend(dict(d, part=name) for d in issues)
        if selected:
            for voice in voices:
                voice["measures"] = [b for b in voice["measures"] if b["number"] in selected]
    return diagnostics
