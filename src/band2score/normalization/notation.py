"""Spell a monophonic timeline on its existing clock, retaining unresolved spans."""

from bisect import bisect_left, bisect_right
from fractions import Fraction
from heapq import heappop, heappush
from itertools import groupby

TYPES = ("whole", "half", "quarter", "eighth", "16th", "32nd", "64th")


def occurrence(event):
    return {key: event[key] for key in ("region_offset", "sequence_offset", "note_offset", "iteration")}


def measures(timeline, minimum_extent=0):
    quarter = timeline["ticks_per_quarter_candidate"]
    meters = {m["tick"]: m for m in timeline["metadata"] if m["kind"] == "meter"}
    if 0 not in meters:
        raise ValueError("Notation requires an opening meter; supply a meter override at tick 0")
    extent = max([minimum_extent, timeline.get("minimum_extent", 0)] + [r["start_ticks"] + r["length_ticks"] for r in timeline["regions"]]
                 + [e["end_tick"] for e in timeline["events"]])
    changes = sorted(meters)
    bars = []
    start = 0
    while start < extent:
        index = bisect_right(changes, start) - 1
        meter = meters[changes[index]]
        beats, unit = meter["beats"], meter["beat_type"]
        group = 3 if beats > 3 and beats % 3 == 0 else 1
        beat = Fraction(quarter * 4 * group, unit)
        width = beat * (beats // group)
        if width.denominator != 1 or beat.denominator != 1:
            raise ValueError("Meter cannot be represented on the project tick clock")
        end = start + int(width)
        if index + 1 < len(changes) and changes[index + 1] < end:
            raise ValueError(f"Off-bar meter change at tick {changes[index + 1]} requires a measure boundary")
        bars.append(dict(number=len(bars)+1, start_tick=start, end_tick=end, beat_ticks=int(beat),
                         beats=beats, beat_type=unit))
        start = end
    return bars


def vocabulary(quarter, triplet):
    values = []
    ratio = Fraction(2, 3) if triplet else 1
    for power, name in enumerate(TYPES):
        for dots, multiplier in enumerate((1, Fraction(3, 2), Fraction(7, 4))):
            ticks = Fraction(4 * quarter, 2**power) * ratio * multiplier
            if ticks.denominator == 1:
                values.append((int(ticks), name, dots))
    return sorted(values, reverse=True)


def spell(start, end, bar, values, rest):
    """Find a shortest exact spelling, preferring fewer dots on equal-length paths."""
    beat = bar["beat_ticks"]
    queue = [(0, 0, start)]
    cost = {start: (0, 0)}
    previous = {}
    while queue:
        count, dots_used, tick = heappop(queue)
        if tick == end:
            break
        if cost[tick] != (count, dots_used):
            continue
        offset = (tick - bar["start_tick"]) % beat
        for duration, name, dots in values:
            stop = tick + duration
            if stop > end:
                continue
            crosses_beat = offset + duration > beat
            if offset and crosses_beat:
                # In simple meter, familiar half-beat syncopations can span a beat.
                # Keep the midpoint of a four-beat bar visible.
                midpoint = bar["start_tick"] + 2 * beat
                syncopated = (not rest and bar["beats"] in (2, 3, 4) and 2 * offset == beat
                              and duration in (beat, 3 * beat // 2)
                              and not (bar["beats"] == 4 and tick < midpoint < stop))
                if not syncopated:
                    continue
            if rest and crosses_beat:
                # Combine whole beats into aligned groups (e.g. a half rest in 4/4).
                if duration % beat or (tick - bar["start_tick"]) % duration:
                    continue
            next_cost = (count + 1, dots_used + dots)
            if stop not in cost or next_cost < cost[stop]:
                previous[stop] = tick, name, dots
                cost[stop] = next_cost
                heappush(queue, (*next_cost, stop))
    if end not in previous:
        return None
    symbols = []
    tick = end
    while tick != start:
        onset, name, dots = previous[tick]
        symbols.append(dict(start_tick=onset, end_tick=tick, type=name, dots=dots))
        tick = onset
    return symbols[::-1]


def track_spans(events, track, diagnostics):
    """Cluster overlapping occurrences so no arbitrary voice choice loses an attack."""
    spans = []
    for e in sorted(events, key=lambda e: e["onset_tick"]):
        if spans and e["onset_tick"] < spans[-1][1]:
            span = spans[-1]
            span[1] = max(span[1], e["end_tick"])
            span[2].append(e)
        else:
            spans.append([e["onset_tick"], e["end_tick"], [e]])
    for start, end, members in spans:
        if len(members) > 1:
            diagnostics.append(dict(reason="requires_voice_assignment", track=track, start_tick=start,
                                    end_tick=end, events=members))
    return spans


def beam_symbols(symbols, bar):
    def beam_group(symbol):
        if symbol["kind"] != "note" or symbol["type"] not in TYPES[3:]:
            return None
        return ((symbol["start_tick"] - bar["start_tick"]) // bar["beat_ticks"],
                symbol.get("tuplet", {}).get("group_start_tick"))

    for key, run in groupby(symbols, key=beam_group):
        if key is None:
            continue
        notes = list(run)
        if len(notes) < 2:
            continue
        depths = [TYPES.index(note["type"]) - 2 for note in notes]
        for i, note in enumerate(notes):
            beams = []
            for level in range(1, depths[i] + 1):
                before = i > 0 and depths[i-1] >= level
                after = i+1 < len(notes) and depths[i+1] >= level
                if before and after:
                    mark = "continue"
                elif after:
                    mark = "begin"
                elif before:
                    mark = "end"
                else:
                    mark = "forward hook" if i == 0 else "backward hook"
                beams.append(mark)
            note["beams"] = beams


def spell_track(track, events, bars, quarter, diagnostics):
    spans = track_spans(events, track, diagnostics)
    # Partition rests as well as notes at the boundaries of verified triplet groups.
    groups = {}
    for e in events:
        if e["tuplet"]:
            start = e["tuplet"]["group_start_tick"]
            groups[start] = e["tuplet"].get("group_end_tick", start + 3 * e["grid_ticks"])
    boundaries = sorted(set(groups) | set(groups.values()))
    starts = sorted(groups)
    values = {False: vocabulary(quarter, False), True: vocabulary(quarter, True)}
    output = []
    failed = set()
    incomplete_groups = set()
    span_index = 0
    for bar in bars:
        symbols = []
        lo, hi = bar["start_tick"], bar["end_tick"]

        def emit(a, z, members):
            if a == z:
                return
            if not members and (a, z) == (lo, hi):
                symbols.append(dict(kind="rest", full_measure=True, start_tick=a, end_tick=z))
                return
            if len(members) > 1:
                # A polyphonic span can cover one or more slots of a triplet.
                first = max(0, bisect_right(starts, a) - 1)
                incomplete_groups.update(g for g in starts[first:bisect_left(starts, z)] if groups[g] > a)
                symbols.append(dict(kind="unresolved", reason="requires_voice_assignment", start_tick=a, end_tick=z))
                return
            cuts = boundaries[bisect_right(boundaries, a):bisect_right(boundaries, z-1)] + [z]
            for stop in cuts:
                index = bisect_right(starts, a) - 1
                group = starts[index] if index >= 0 and a < groups[starts[index]] else None
                spelling_bar = bar
                if group is not None and groups[group] - group > bar["beat_ticks"]:
                    spelling_bar = dict(bar, start_tick=group, beat_ticks=groups[group]-group)
                pieces = spell(a, stop, spelling_bar, values[group is not None], not members)
                e = members[0] if members else None
                reason = None
                if e and group is not None and (not e["tuplet"] or e["tuplet"]["group_start_tick"] != group):
                    reason = "conflicting_tuplet_membership"
                elif not pieces:
                    reason = "unspellable_interval"
                if reason:
                    if group is not None:
                        incomplete_groups.add(group)
                    details = dict(reason=reason, start_tick=a, end_tick=stop)
                    if e:
                        details["occurrence"] = occurrence(e)
                        failed.add(tuple(occurrence(e).values()))
                    diagnostics.append(dict(details, track=track, measure=bar["number"], event=e))
                    symbols.append(dict(details, kind="unresolved"))
                else:
                    for piece in pieces:
                        piece["kind"] = "note" if e else "rest"
                        if e:
                            piece.update(pitch=e["pitch"], occurrence=occurrence(e),
                                         tie_stop=piece["start_tick"] > e["onset_tick"],
                                         tie_start=piece["end_tick"] < e["end_tick"])
                        if group is not None:
                            piece["tuplet"] = dict(actual=3, normal=2, group_start_tick=group,
                                                  start=piece["start_tick"] == group,
                                                  stop=piece["end_tick"] == groups[group])
                    symbols.extend(pieces)
                a = stop

        cursor = lo
        while span_index < len(spans) and spans[span_index][0] < hi:
            start, end, members = spans[span_index]
            emit(cursor, max(lo, start), [])
            cursor = min(hi, end)
            emit(max(lo, start), cursor, members)
            if end > hi:
                break
            span_index += 1
        emit(cursor, hi, [])
        output.append(dict(bar, symbols=symbols))
    # Defer the other slots as well when a tuplet cannot be represented in one voice.
    for event in events:
        tuplet = event["tuplet"]
        if tuplet and tuplet["group_start_tick"] in incomplete_groups:
            failed.add(tuple(occurrence(event).values()))
            diagnostics.append(dict(reason="incomplete_tuplet", track=track, event=event))
    # An unresolved fragment invalidates the entire tie chain for that occurrence.
    for bar in output:
        for symbol in bar["symbols"]:
            group = symbol.get("tuplet", {}).get("group_start_tick")
            invalid_note = symbol["kind"] == "note" and tuple(symbol["occurrence"].values()) in failed
            if invalid_note or group in incomplete_groups:
                symbol.update(kind="unresolved", reason="incomplete_tuplet" if group in incomplete_groups
                              else "unspellable_occurrence")
                for field in ("tuplet", "tie_start", "tie_stop", "type", "dots"):
                    symbol.pop(field, None)
        beam_symbols(bar["symbols"], bar)
    return output


def notation(rhythm, selected_measures=None):
    bars = measures(rhythm)
    selected = set(selected_measures or ())
    if selected - {bar["number"] for bar in bars}:
        raise ValueError("Requested measure is outside the notation timeline")
    tracks = {r["track_name_candidate"]: [] for r in rhythm["regions"]}
    for event in rhythm["events"]:
        tracks.setdefault(event["track_name_candidate"], []).append(event)
    diagnostics = []
    parts = {}
    for track, events in tracks.items():
        result = spell_track(track, events, bars, rhythm["ticks_per_quarter_candidate"], diagnostics)
        parts[track] = [bar for bar in result if not selected or bar["number"] in selected]
    return dict(format="band2score.notation.v1", sha256=rhythm["sha256"], tracks=parts,
                ticks_per_quarter_candidate=rhythm["ticks_per_quarter_candidate"], metadata=rhythm["metadata"],
                crop=rhythm.get("crop"), notation_diagnostics=diagnostics, rhythm_diagnostics=rhythm["rhythm_diagnostics"],
                placement_diagnostics=rhythm["diagnostics"], inspection_warnings=rhythm["inspection_warnings"],
                metadata_diagnostics=rhythm["metadata_diagnostics"])
