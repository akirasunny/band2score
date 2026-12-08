"""Assign pitched occurrences to written chords, voices and staves."""

from collections import defaultdict
from statistics import median

from .notation import measures, occurrence, spell_track

NATURALS = dict(C=0, D=2, E=4, F=5, G=7, A=9, B=11)
FIFTHS = dict(C=0, D=2, E=4, F=-1, G=1, A=3, B=5)
LAYOUTS = {"treble": ["treble"], "bass": ["bass"], "grand": ["treble", "bass"]}


def written_pitch(pitch, key):
    fifths = 0
    if key:
        tonic = key["tonic"]
        fifths = FIFTHS[tonic[0]] + 7 * (tonic.count("#") - tonic.count("b"))
        if key["mode"] == "minor":
            fifths -= 3
    signature = dict.fromkeys(NATURALS, 0)
    order = "FCGDAEB" if fifths > 0 else "BEADGCF"
    for index in range(abs(fifths)):
        signature[order[index % 7]] += 1 if fifths > 0 else -1
    candidates = []
    for step, natural in NATURALS.items():
        alter = (pitch - natural + 6) % 12 - 6
        if abs(alter) <= 2:
            rank = (abs(alter - signature[step]), abs(alter), alter * (-1 if fifths >= 0 else 1))
            candidates.append((rank, step, alter, (pitch - natural - alter) // 12 - 1))
    _, step, alter, octave = min(candidates)
    return dict(step=step, alter=alter, octave=octave)


def staff_groups(events, layout):
    attacks = defaultdict(list)
    for e in events:
        attacks[e["onset_tick"]].append(e)
    if layout is None:
        pitches = [e["pitch"] for e in events]
        wide_chords = sum(max(e["pitch"] for e in chord)-min(e["pitch"] for e in chord) > 12
                          for chord in attacks.values())
        if wide_chords and min(pitches) < 60 < max(pitches):
            layout = "grand"
        else:
            layout = "bass" if pitches and median(pitches) < 58 else "treble"
    staffs = [[] for _ in LAYOUTS[layout]]
    centers = [72, 48]
    for tick in sorted(attacks):
        notes = sorted(attacks[tick], key=lambda e: e["pitch"])
        if layout != "grand":
            staffs[0].extend(notes)
            continue
        def cost(split):
            total = 0
            for staff, hand in enumerate((notes[split:], notes[:split])):
                if hand:
                    pitches = [e["pitch"] for e in hand]
                    low, high = ((60, 81), (40, 60))[staff]
                    total += sum(max(low-p, p-high, 0) for p in pitches)
                    total += abs(median(pitches)-centers[staff]) / 2
                    total += max(0, max(pitches)-min(pitches)-12) * 2
                    total += 2
            return total
        split = min(range(len(notes)+1), key=cost)
        for i, hand in enumerate((notes[split:], notes[:split])):
            if hand:
                staffs[i].extend(hand)
                centers[i] = median(e["pitch"] for e in hand)
    return layout, staffs


def voices(events):
    buckets = defaultdict(list)
    for e in events:
        t = e["tuplet"]
        group = (e["grid_ticks"], t["group_start_tick"], t["slot"]) if t else ()
        buckets[e["onset_tick"], e["end_tick"], group].append(e)
    lanes = []
    for (start, end, _), members in sorted(buckets.items()):
        # A repeated unison needs its own identity and attack in a separate voice.
        layers = []
        for e in sorted(members, key=lambda n: n["pitch"]):
            layer = next((g for g in layers if g[-1]["pitch"] != e["pitch"]), None)
            if layer is None:
                layer = []
                layers.append(layer)
            layer.append(e)
        for chord in layers:
            center = median(e["pitch"] for e in chord)
            free = [lane for lane in lanes if lane[-1][0]["end_tick"] <= start]
            if lanes and len(free) == len(lanes):
                # A new monophonic passage belongs in the primary voice. An
                # empty primary voice makes MuseScore synthesize hidden rests.
                lane = lanes[0]
            elif free:
                lane = min(free, key=lambda v: (abs(center-median(e["pitch"] for e in v[-1])), -v[-1][0]["end_tick"]))
            else:
                lane = []
                lanes.append(lane)
            lane.append(chord)
    return lanes or [[]]


def arrange(rhythm, overrides=None, selected_measures=None):
    bars = measures(rhythm)
    selected = set(selected_measures or ())
    if selected - {b["number"] for b in bars}:
        raise ValueError("Requested measure is outside the arrangement")
    tracks = {r["track_name_candidate"]: [] for r in rhythm["regions"]}
    names = {r["track_name_candidate"]: r.get("track_name") for r in rhythm["regions"]}
    for e in rhythm["events"]:
        tracks.setdefault(e["track_name_candidate"], []).append(e)
    overrides = {} if overrides is None else overrides
    if not isinstance(overrides, dict) or overrides.keys() - tracks.keys():
        raise ValueError("Staff overrides must map discovered track names to layouts")
    if any(not isinstance(v, str) or v not in LAYOUTS for v in overrides.values()):
        raise ValueError("Staff layout must be treble, bass or grand")
    parts = {}
    diagnostics = []
    keys = []
    for event in rhythm["metadata"]:
        if event["kind"] == "key":
            tonic = event["tonic"]
            if tonic[:1] in NATURALS and tonic[1:] in ("", "#", "b"):
                keys.append(event)
            else:
                diagnostics.append(dict(reason="unknown_key_spelling", event=event))
                keys.append(dict(tick=event["tick"], tonic="C", mode="major"))
    for track, events in tracks.items():
        layout, staffs = staff_groups(events, overrides.get(track))
        parts[track] = dict(layout=layout, staves=[], name=names.get(track) or track)
        for staff, clef in zip(staffs, LAYOUTS[layout]):
            written = []
            for lane in voices(staff):
                members = {}
                for chord in lane:
                    head = chord[0]
                    key = next((k for k in reversed(keys) if k["tick"] <= head["onset_tick"]), None)
                    members[tuple(occurrence(head).values())] = [
                        dict(pitch=e["pitch"], occurrence=occurrence(e), written=written_pitch(e["pitch"], key))
                        for e in chord]
                result = spell_track(track, [chord[0] for chord in lane], bars,
                                     rhythm["ticks_per_quarter_candidate"], diagnostics)
                for bar in result:
                    for symbol in bar["symbols"]:
                        if "occurrence" in symbol:
                            symbol["notes"] = members[tuple(symbol.pop("occurrence").values())]
                            symbol.pop("pitch", None)
                written.append(result)
            for aligned in zip(*written):
                primary = next((i for i,b in enumerate(aligned) if any(s["kind"] != "rest" for s in b["symbols"])), 0)
                for i,bar in enumerate(aligned):
                    for symbol in bar["symbols"]:
                        if symbol["kind"] == "rest":
                            symbol["visible"] = i == primary
            parts[track]["staves"].append(dict(clef=clef, voices=[
                dict(number=i, measures=[b for b in voice if not selected or b["number"] in selected])
                for i,voice in enumerate(written, 1)]))
    tempos = [e for e in rhythm["metadata"] if e["kind"] == "tempo"]
    directions = []
    for i,event in enumerate(tempos):
        # Coalesce closely spaced playback marks into a visible start and end.
        gap = rhythm["ticks_per_quarter_candidate"]
        interior = (0 < i < len(tempos)-1 and event["tick"]-tempos[i-1]["tick"] <= gap
                    and tempos[i+1]["tick"]-event["tick"] <= gap)
        if interior:
            before = event["bpm"] - tempos[i-1]["bpm"]
            after = tempos[i+1]["bpm"] - event["bpm"]
            interior = before * after >= 0
        directions.append(dict(event, visible=not interior))
    return dict(format="band2score.arrangement.v1", sha256=rhythm["sha256"], parts=parts,
                ticks_per_quarter_candidate=rhythm["ticks_per_quarter_candidate"], metadata=rhythm["metadata"],
                tempo_directions=directions, arrangement_diagnostics=diagnostics, crop=rhythm.get("crop"),
                rhythm_diagnostics=rhythm["rhythm_diagnostics"], placement_diagnostics=rhythm["diagnostics"],
                inspection_warnings=rhythm["inspection_warnings"], metadata_diagnostics=rhythm["metadata_diagnostics"])
