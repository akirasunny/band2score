"""Conventional percussion display mappings and attack-based single-staff notation."""

from collections import defaultdict
from fractions import Fraction

from .notation import beam_symbols, measures, spell, vocabulary

# Provisional display choices from the accepted legacy percussion parts.
KIT = {
    36: ("Bass Drum", "F", 4), 38: ("Acoustic Snare", "C", 5),
    40: ("Electric Snare", "C", 5), 42: ("Closed Hi-Hat", "G", 5),
    43: ("High Floor Tom", "A", 4), 45: ("Low Tom", "B", 4),
    46: ("Open Hi-Hat", "G", 5), 47: ("Low-Mid Tom", "D", 5),
    48: ("Hi-Mid Tom", "E", 5), 51: ("Ride Cymbal", "F", 5),
    57: ("Crash Cymbal 2", "A", 5),
}


def instrument(pitch, override):
    name, step, octave = KIT.get(pitch, (f"Unmapped {pitch}", "F", 4))
    result = dict(name=name, step=step, octave=octave, notehead="x" if pitch in (42,46,51,57) else "normal")
    if not isinstance(override, dict) or override.keys() - result.keys():
        raise ValueError(f"Invalid percussion mapping for MIDI {pitch}")
    result.update(override)
    if (not isinstance(result["name"], str) or not result["name"].strip()
            or result["step"] not in tuple("ABCDEFG") or type(result["octave"]) is not int
            or not 0 <= result["octave"] <= 9 or result["notehead"] not in ("normal","x","diamond","circle-x")):
        raise ValueError(f"Invalid percussion display fields for MIDI {pitch}")
    return result


def attack_positions(hits, quarter):
    """Recognize fully occupied, locally regular sixteenth-triplet groups."""
    step = quarter // 4
    triplet = quarter // 6
    candidates = defaultdict(set)
    for hit in hits:
        tick = hit["onset_tick"]
        slot = round(Fraction(tick,triplet))
        candidates[slot//3].add(tick)
    positions = []
    groups = set()
    for group, ticks in candidates.items():
        slots = {round(Fraction(t,triplet)) for t in ticks}
        if len(slots) == 3 and all(abs(t-round(Fraction(t,triplet))*triplet) <= triplet//8 for t in ticks):
            groups.add(group)
    for hit in hits:
        tick = hit["onset_tick"]
        slot = round(Fraction(tick,triplet))
        if slot//3 in groups:
            positions.append((slot*triplet, slot//3*3*triplet))
        else:
            positions.append((round(Fraction(tick,step))*step, None))
    return positions


def voice_bar(bar, hits, quarter, visible, stem, triplets):
    symbols = []
    cursor = bar["start_tick"]
    values = vocabulary(quarter, False)

    def gap(end):
        if cursor == end:
            return
        if cursor == bar["start_tick"] and end == bar["end_tick"]:
            symbols.append(dict(kind="rest", start_tick=cursor, end_tick=end, full_measure=True, visible=visible))
            return
        rests = spell(cursor,end,bar,values,True)
        if not rests:
            raise ValueError(f"Unspellable percussion rest at tick {cursor}")
        symbols.extend(dict(piece,kind="rest",visible=visible) for piece in rests)

    ticks = sorted(hits)
    for i,tick in enumerate(ticks):
        gap(tick)
        limit = min(bar["end_tick"], ticks[i+1] if i+1 < len(ticks) else bar["end_tick"])
        # Limit a hit to a beat and prefer a beat-aligned quarter, eighth or shorter value.
        if tick in triplets:
            duration = quarter // 6
            if tick+duration > limit:
                raise ValueError(f"Triplet crosses a measure or attack boundary at tick {tick}")
            cursor = tick + duration
            group = triplets[tick]
            symbols.append(dict(kind="note", start_tick=tick, end_tick=cursor, type="16th", dots=0,
                                notes=hits[tick], stem=stem, tuplet=dict(actual=3, normal=2, group_start_tick=group,
                                start=tick==group, stop=cursor==group+3*duration)))
            continue
        for duration, typ, dots in values:
            if (not dots and duration <= min(quarter, bar["beat_ticks"], limit-tick)
                    and (tick-bar["start_tick"]) % duration == 0):
                break
        else:
            raise ValueError(f"Unspellable percussion attack at tick {tick}")
        cursor = tick + duration
        symbols.append(dict(kind="note", start_tick=tick, end_tick=cursor, type=typ, dots=0,
                            notes=hits[tick], stem=stem))
    gap(bar["end_tick"])
    beam_symbols(symbols, bar)
    return dict(bar, symbols=symbols)


def percussion_parts(timeline, overrides, omit_unavailable=False):
    percussion = timeline["percussion"]
    names = {r["track_name_candidate"] for r in percussion["regions"]}
    if not isinstance(overrides,dict) or overrides.keys() - names:
        raise ValueError("Percussion mappings must be keyed by discovered Drummer track name")
    for name, mapping in overrides.items():
        if not isinstance(mapping,dict):
            raise ValueError(f"Expected a MIDI mapping for {name}")
        for key, fields in mapping.items():
            if not key.isascii() or not key.isdigit() or not 0 <= int(key) <= 127 or str(int(key)) != key:
                raise ValueError(f"Invalid MIDI number {key}")
            instrument(int(key),fields)
    diagnostics = []
    for d in percussion["diagnostics"]:
        if "unplaced_offsets" in d:
            if not omit_unavailable:
                raise ValueError(f"{d['track_name_candidate']}: {d['reason']} at region {d['region_offset']}")
            names.discard(d["track_name_candidate"])
            diagnostics.append(dict(track=d["track_name_candidate"], reason="omitted_unavailable_track",
                                    detail=d["reason"], region_offset=d["region_offset"]))
    quarter = timeline["ticks_per_quarter_candidate"]
    cut = (timeline.get("crop") or {}).get("original_start_tick", 0)
    grouped = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    end = 0
    for region in percussion["regions"]:
        if region["track_name_candidate"] not in names:
            continue
        timing = region["timing_candidates"]
        end = max(end, timing["start_ticks"] + timing["length_ticks"] - cut)
    by_track = defaultdict(list)
    triplets = defaultdict(dict)
    for hit in percussion["events"]:
        by_track[hit["track_name_candidate"]].append(hit)
    for name in names:
        hits = by_track[name]
        for hit,(tick,group) in zip(hits,attack_positions(hits,quarter)):
            grouped[name][tick][hit["midi_note"]].append(hit["note_offset"])
            if group is not None:
                triplets[name][tick] = group
            end = max(end,tick+1)
    bars = measures(timeline, minimum_extent=end)
    parts = {}
    for name in sorted(names):
        kit = {}
        voices = [[],[]]
        independent = False
        mapping = overrides.get(name,{})
        for bar in bars:
            hands = [defaultdict(list),defaultdict(list)]
            for tick, chord in grouped[name].items():
                if not bar["start_tick"] <= tick < bar["end_tick"]:
                    continue
                for pitch, offsets in sorted(chord.items()):
                    if pitch not in kit:
                        kit[pitch] = instrument(pitch,mapping.get(str(pitch),{}))
                        if pitch not in KIT and str(pitch) not in mapping:
                            diagnostics.append(dict(track=name, reason="unmapped_instrument", midi_note=pitch))
                    if len(offsets)>1:
                        diagnostics.append(dict(track=name, reason="shared_written_hit", tick=tick,
                                                midi_note=pitch, source_offsets=offsets))
                    hands[int(pitch==36)][tick].append(dict(midi_note=pitch, **kit[pitch]))
            upper,lower = hands
            split = bool(upper and lower and upper.keys()!=lower.keys()
                         and not (triplets[name].keys() & (upper.keys() | lower.keys())))
            independent |= split
            if not split:
                for tick,members in lower.items():
                    upper[tick].extend(members)
                lower.clear()
            voices[0].append(voice_bar(bar,upper,quarter,True,"up" if split else None,triplets[name]))
            voices[1].append(voice_bar(bar,lower,quarter,False,"down" if split else None,triplets[name]))
        lanes = [dict(number=i,measures=v) for i,v in enumerate(voices[:2 if independent else 1],1)]
        parts[name] = dict(instruments=kit, staves=[dict(clef="percussion",voices=lanes)])
    return parts,end,diagnostics
