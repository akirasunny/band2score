"""Interpret a track's volume automation over its sounding intervals."""

from bisect import bisect_left, bisect_right
from collections import defaultdict
from dataclasses import asdict, dataclass
from itertools import groupby, pairwise
from math import ceil, floor
from operator import itemgetter

from .percussion import percussion_parts


@dataclass(frozen=True)
class DynamicsSettings:
    tolerance: float = 4
    minimum_change: float = 10
    level_boundaries: tuple = (15, 35, 55, 75, 95, 115)
    grid_quarters: float = 0.25
    minimum_beats: float = 0.5
    articulation_gap_quarters: float = 1 / 16  # Two independently displaced endpoints (quarter/32 each).


LEVELS = ("ppp", "pp", "p", "mp", "mf", "f", "ff")
TICK = itemgetter("tick")


def written_hit_intervals(part, owners):
    for voice in part["staves"][0]["voices"]:
        for bar in voice["measures"]:
            for symbol in bar["symbols"]:
                for member in symbol.get("notes", []):
                    for offset in member["source_offsets"]:
                        yield owners[offset], (symbol["start_tick"], symbol["end_tick"])


def sounding_intervals(timeline, owners):
    intervals = defaultdict(list)
    for note in timeline["events"]:
        intervals[note["track_id"]].append((note["onset_tick"], note["end_tick"]))

    drums = timeline["percussion"]
    hit_owners = {hit["note_offset"]: hit.get("track_id") for hit in drums["events"]}
    diagnostics = []
    if owners.intersection(hit_owners.values()):
        # Use the durations actually assigned to drum voices, including triplets.
        try:
            parts, _, issues = percussion_parts(timeline, {}, omit_unavailable=True)
        except ValueError as error:
            return intervals, [dict(reason="unavailable_percussion_timing", detail=str(error))]
        diagnostics.extend(d for d in issues if d["reason"] == "omitted_unavailable_track")
        for part in parts.values():
            for owner, span in written_hit_intervals(part, hit_owners):
                intervals[owner].append(span)
    return intervals, diagnostics


def merged_intervals(intervals):
    merged = []
    for start, end in sorted(intervals):
        if merged and start <= merged[-1][1]:
            merged[-1] = merged[-1][0], max(end, merged[-1][1])
        elif end > start:
            merged.append((start, end))
    return merged


def sample(points, tick):
    index = bisect_right(points, tick, key=TICK)
    left = points[index - 1]
    if left["tick"] == tick or index == len(points):
        return dict(left, tick=tick)
    right = points[index]
    fraction = (tick - left["tick"]) / (right["tick"] - left["tick"])
    return dict(tick=tick, value=left["value"] + fraction * (right["value"] - left["value"]),
                source_offsets=list(dict.fromkeys(left["source_offsets"] + right["source_offsets"])))


def simplify(points, tolerance):
    """Retain endpoints and recursively significant vertical errors using a work stack."""
    kept = {0, len(points) - 1}
    pending = [(0, len(points) - 1)]
    while pending:
        first, last = pending.pop()
        if last <= first + 1:
            continue
        left, right = points[first], points[last]
        slope = (right["value"] - left["value"]) / (right["tick"] - left["tick"])
        largest = tolerance
        split = None
        for i in range(first + 1, last):
            p = points[i]
            error = abs(p["value"] - left["value"] - slope * (p["tick"] - left["tick"]))
            if error > largest:
                largest, split = error, i
        if split is not None:
            kept.add(split)
            pending.extend(((first, split), (split, last)))
    return [points[i] for i in sorted(kept)]


def minimum_ramp(tick, meters, quarter, settings):
    index = bisect_right(meters, tick, key=TICK)
    if not index:
        return quarter * settings.minimum_beats
    meter = meters[index - 1]
    group = 3 if meter["beats"] > 3 and meter["beats"] % 3 == 0 else 1
    return quarter * 4 * group / meter["beat_type"] * settings.minimum_beats


def quantized_positions(anchors, lower, upper, cut, quarter, meters, settings):
    grid = quarter * settings.grid_quarters

    def clamp(tick):
        return max(lower, min(upper, round(tick)))

    positions = [clamp(round((cut + p["tick"]) / grid) * grid - cut) for p in anchors]
    for (a, b), (begin, finish) in zip(pairwise(anchors), pairwise(positions)):
        if (begin == finish and abs(b["value"] - a["value"]) >= settings.minimum_change
                and b["tick"] - a["tick"] >= minimum_ramp(a["tick"], meters, quarter, settings)):
            # Switch the whole span to integer ticks so neighboring wedges stay ordered.
            return [clamp(p["tick"]) for p in anchors]
    return positions


def phrasing_intervals(run, spans, max_gap, tolerance):
    """Continue a curve over a brief articulation when volume is stable through the gap."""
    phrases = []
    for start, end in spans:
        if phrases:
            release = phrases[-1][1]
            if start - release <= max_gap and run[0]["tick"] <= release < start <= run[-1]["tick"]:
                left = bisect_right(run, release, key=TICK)
                right = bisect_left(run, start, key=TICK)
                values = [sample(run, release)["value"], sample(run, start)["value"]]
                values.extend(p["value"] for p in run[left:right])
                if max(values) - min(values) <= tolerance:
                    phrases[-1] = (phrases[-1][0], end)
                    continue
        phrases.append((start, end))
    return phrases


def interpret_track(curve, intervals, quarter, meters, cut, settings, *, pitched=True):
    events = []
    decisions = []
    last_level = None
    last_value = None

    def mark(point, tick, reason):
        nonlocal last_level, last_value
        value = point["value"]
        level = LEVELS[bisect_right(settings.level_boundaries, value)]
        item = dict(tick=tick, original_tick=cut + tick, sample_tick=point["tick"],
                    source_offsets=point["source_offsets"], value=value, level=level)
        if level == last_level:
            decisions.append(dict(item, reason="repeated_level"))
        elif reason == "entrance" and last_value is not None and abs(value - last_value) < settings.minimum_change:
            decisions.append(dict(item, reason="insignificant_reentry"))
        else:
            events.append(dict(item, kind="dynamic", reason=reason))
            last_level, last_value = level, value

    points = curve["points"]
    spans = merged_intervals(intervals)
    # Explain excluded samples by contiguous silence, keeping diagnostics compact.
    ends = [end for _, end in spans]

    def sounding(point):
        index = bisect_left(ends, point["tick"])
        return index < len(spans) and spans[index][0] <= point["tick"]

    for audible, group in groupby(points, sounding):
        if not audible:
            silent = list(group)
            decisions.append(dict(reason="silence", sample_tick=silent[0]["tick"],
                                  sample_end_tick=silent[-1]["tick"], sample_count=len(silent),
                                  source_offsets=silent[0]["source_offsets"] + silent[-1]["source_offsets"]))

    for valid, group in groupby(points, lambda p: p["value"] is not None):
        run = list(group)
        if not valid:
            decisions.extend(dict(reason="ambiguous_volume", tick=p["tick"], source_offsets=p["source_offsets"])
                             for p in run)
            last_level = last_value = None
            continue
        phrases = phrasing_intervals(run, spans, quarter * settings.articulation_gap_quarters,
                                    settings.tolerance) if pitched else spans
        for start, end in phrases:
            lo = max(start, run[0]["tick"])
            hi = min(end, run[-1]["tick"])
            if run[-1] is points[-1] and lo > hi:
                # An entrance after the final anchor inherits its held level.
                hi = lo
            if lo > hi or lo >= end:
                continue
            left = bisect_right(run, lo, key=TICK)
            right = bisect_left(run, hi, key=TICK)
            samples = [sample(run, lo), *run[left:right]]
            if hi > lo:
                samples.append(sample(run, hi))
            anchors = simplify(samples, settings.tolerance)
            if len(anchors) < len(samples):
                decisions.append(dict(reason="simplified_curve", sample_tick=lo, sample_end_tick=hi,
                                      removed_points=len(samples) - len(anchors),
                                      source_offsets=samples[0]["source_offsets"] + samples[-1]["source_offsets"]))
            lower = ceil(lo)
            upper = min(end, ceil(hi)) if run[-1] is points[-1] else floor(hi)
            if lower > upper:
                decisions.append(dict(reason="no_representable_tick", tick=lo, end_tick=hi,
                                      source_offsets=samples[0]["source_offsets"]))
                continue
            mark(anchors[0], lower, "entrance")
            positions = quantized_positions(anchors, lower, upper, cut, quarter, meters, settings)
            for (a, b), (begin, finish) in zip(pairwise(anchors), pairwise(positions)):
                diff = b["value"] - a["value"]
                evidence = dict(sample_tick=a["tick"], sample_end_tick=b["tick"],
                                source_offsets=list(dict.fromkeys(a["source_offsets"] + b["source_offsets"])))
                if abs(diff) < settings.minimum_change:
                    decisions.append(dict(evidence, reason="below_minimum_change"))
                    continue
                if b["tick"] - a["tick"] < minimum_ramp(a["tick"], meters, quarter, settings):
                    if finish == end:
                        decisions.append(dict(evidence, reason="change_at_release"))
                    else:
                        mark(b, finish, "short_change")
                    continue
                if begin >= finish:
                    mark(b, finish, "collapsed_ramp")
                    continue
                mark(a, begin, "ramp_start")
                events.append(dict(evidence, kind="hairpin", direction="crescendo" if diff > 0 else "diminuendo",
                                   tick=begin, end_tick=finish, original_tick=cut + begin,
                                   original_end_tick=cut + finish))
                mark(b, finish, "ramp_end")

    # If several steps snap together, the last level is the one effective there.
    levels = {}
    for e in events:
        if e["kind"] == "dynamic":
            if e["tick"] in levels:
                decisions.append(dict(levels[e["tick"]], reason="superseded_at_tick"))
            levels[e["tick"]] = e
    result = []
    previous = None
    for e in events:
        if e["kind"] == "dynamic":
            if e is not levels[e["tick"]]:
                continue
            if previous == e["level"]:
                decisions.append(dict(e, reason="repeated_level"))
                continue
            previous = e["level"]
        result.append(e)
    return dict(track_id=curve["track_id"], track_name=curve["track_name"], sounding_intervals=spans,
                events=result, decisions=decisions)


def interpret_dynamics(timeline, settings=DynamicsSettings()):
    curves = timeline["automation"]["curves"]
    intervals, diagnostics = sounding_intervals(timeline, {c["track_id"] for c in curves})
    meters = sorted((m for m in timeline["metadata"] if m["kind"] == "meter"), key=TICK)
    cut = (timeline.get("crop") or {}).get("original_start_tick", 0)
    pitched_owners = {e["track_id"] for e in timeline["events"]}
    tracks = [interpret_track(c, intervals[c["track_id"]], timeline["ticks_per_quarter_candidate"],
                              meters, cut, settings, pitched=c["track_id"] in pitched_owners) for c in curves]
    return dict(settings=asdict(settings), tracks=tracks, diagnostics=diagnostics)
