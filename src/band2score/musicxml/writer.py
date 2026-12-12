from collections import defaultdict
from itertools import groupby
import xml.etree.ElementTree as ET

from ..normalization.arrangement import FIFTHS


def element(parent, tag, value=None, **attrs):
    node = ET.SubElement(parent, tag, attrs)
    if value is not None:
        node.text = str(value)
    return node


def attributes(measure, events, staves, divisions):
    attr = element(measure, "attributes")
    if divisions:
        element(attr, "divisions", divisions)
    for event in sorted(events, key=lambda e: e["kind"]):
        if event["kind"] == "key":
            tonic = event["tonic"]
            if tonic[:1] not in FIFTHS or tonic[1:] not in ("", "#", "b"):
                raise ValueError(f"Cannot encode key {tonic!r}; supply a key override")
            key = element(attr, "key")
            fifths = FIFTHS[tonic[0]] + 7*(tonic.count("#")-tonic.count("b")) - 3*(event["mode"] == "minor")
            element(key, "fifths", fifths)
            element(key, "mode", event["mode"])
        elif event["kind"] == "meter":
            time = element(attr, "time")
            element(time, "beats", event["beats"])
            element(time, "beat-type", event["beat_type"])
    if divisions:
        if len(staves) > 1:
            element(attr, "staves", len(staves))
        for number, staff in enumerate(staves, 1):
            clef = element(attr, "clef", number=str(number))
            if staff["clef"] == "percussion":
                element(clef, "sign", "percussion")
                element(clef, "line", 2)
                continue
            bass = staff["clef"] == "bass"
            element(clef, "sign", "F" if bass else "G")
            element(clef, "line", 4 if bass else 2)


def tempo(measure, event):
    if event["visible"]:
        direction = element(measure, "direction", placement="above")
        mark = element(element(direction, "direction-type"), "metronome")
        element(mark, "beat-unit", "quarter")
        element(mark, "per-minute", event["bpm"])
        element(direction, "sound", tempo=str(event["bpm"]))
    else:
        element(measure, "sound", tempo=str(event["bpm"]))


def dynamics_xml(measure, event, offset):
    direction = element(measure, "direction", placement=event["placement"])
    marking = element(direction, "direction-type")
    if event["kind"] == "dynamic":
        element(element(marking, "dynamics"), event["level"])
    else:
        # The arrangement permits one active hairpin per part.
        wedge = event["direction"] if event["kind"] == "start" else "stop"
        element(marking, "wedge", type=wedge, number="1")
    if offset:
        element(direction, "offset", offset)
    element(direction, "staff", event["staff"])


def measure_dynamics(part, bars):
    """Validate the arranged pairs before reusing wedge number 1 in each part."""
    by_measure = defaultdict(list)
    by_number = {bar["number"]: bar for bar in bars}
    active = None
    for event in part.get("dynamics_directions", []):
        bar = by_number.get(event["measure"])
        tick = event["tick"]
        if (bar is None or tick != bar["start_tick"] + event["offset_ticks"]
                or not bar["start_tick"] <= tick <= bar["end_tick"]
                or (tick == bar["end_tick"] and bar is not bars[-1])):
            raise ValueError(f"Dynamics direction outside its arranged measure at tick {tick}")
        if event["kind"] == "start":
            if active is not None:
                raise ValueError(f"Overlapping hairpins at tick {tick}")
            active = event
        elif event["kind"] == "stop":
            if active is None or active["pair_id"] != event["pair_id"] or tick <= active["tick"]:
                raise ValueError(f"Invalid hairpin stop at tick {tick}")
            active = None
        by_measure[event["measure"]].append(event)
    if active is not None:
        raise ValueError(f"Missing stop for hairpin {active['pair_id']}")
    return by_measure


def symbol_xml(measure, s, voice, staff, pid):
    for i, member in enumerate(s.get("notes", [None])):
        attrs = {} if s.get("visible", True) else {"print-object": "no"}
        for key in ("attack", "release"):
            if s.get(key):
                attrs[key] = str(s[key])
        note = element(measure, "note", **attrs)
        if i:
            element(note, "chord")
        if member and "midi_note" in member:
            pitch = element(note, "unpitched")
            element(pitch, "display-step", member["step"])
            element(pitch, "display-octave", member["octave"])
        elif member:
            pitch = element(note, "pitch")
            written = member["written"]
            element(pitch, "step", written["step"])
            if written["alter"]:
                element(pitch, "alter", written["alter"])
            element(pitch, "octave", written["octave"])
        else:
            element(note, "rest", **({"measure":"yes"} if s.get("full_measure") else {}))
        element(note, "duration", s["end_tick"] - s["start_tick"])
        ties = [kind for kind in ("stop","start") if s.get("tie_"+kind)]
        for kind in ties:
            element(note, "tie", type=kind)
        if member and "midi_note" in member:
            element(note, "instrument", id=f"{pid}-I{member['midi_note']}")
        element(note, "voice", voice)
        if "type" in s:
            element(note, "type", s["type"])
            for _ in range(s["dots"]):
                element(note, "dot")
        tuplet = s.get("tuplet", {})
        if tuplet:
            modification = element(note, "time-modification")
            element(modification, "actual-notes", tuplet["actual"])
            element(modification, "normal-notes", tuplet["normal"])
        if s.get("stem"):
            element(note, "stem", s["stem"])
        if member and member.get("notehead", "normal") != "normal":
            element(note, "notehead", member["notehead"])
        element(note, "staff", staff)
        for level, beam in enumerate(s.get("beams", []) if not i else [], 1):
            element(note, "beam", beam, number=str(level))
        endpoints = [kind for kind in ("start","stop") if not i and tuplet.get(kind)]
        if ties or endpoints:
            notation = element(note, "notations")
            for kind in ties:
                element(notation, "tied", type=kind)
            for kind in endpoints:
                element(notation, "tuplet", type=kind)


def hidden_rest(symbol):
    return symbol["kind"] == "rest" and not symbol.get("visible", True)


def serialize(score, used_ids=(), *, include_dynamics=True):
    root = ET.Element("score-partwise", version="4.0")
    if score.get("provenance"):
        misc = element(element(root,"identification"),"miscellaneous")
        for key,value in score["provenance"].items():
            element(misc,"miscellaneous-field",value,name=key)
    listing = element(root, "part-list")
    if not score["parts"]:
        raise ValueError("No pitched parts to export")
    for number, (name, part) in enumerate(score["parts"].items(), 1):
        pid = f"P{number}"
        kit = part.get("instruments", {})
        while pid in used_ids or any(f"{pid}-I{pitch}" in used_ids for pitch in kit):
            pid += "D"
        definition = element(listing, "score-part", id=pid)
        element(definition, "part-name", part.get("name", name))
        for pitch, info in sorted(kit.items()):
            item = element(definition, "score-instrument", id=f"{pid}-I{pitch}")
            element(item, "instrument-name", info["name"])
        for pitch in sorted(kit):
            item = element(definition, "midi-instrument", id=f"{pid}-I{pitch}")
            element(item, "midi-channel", 10)
            element(item, "midi-unpitched", pitch+1)
        xml = element(root, "part", id=pid)
        staves = part["staves"]
        lanes = [(n,v["measures"]) for n,staff in enumerate(staves,1) for v in staff["voices"]]
        events = [e for e in score["metadata"] if e["kind"] in ("meter","key")]
        if "instruments" in part:
            events = [e for e in events if e["kind"] == "meter"]
        if number == 1:
            events += score["tempo_directions"]
        events.sort(key=lambda e:e["tick"])
        if not lanes[0][1]:
            raise ValueError("No pitched measures to export")
        if any(e["tick"] < 0 or e["tick"] >= lanes[0][1][-1]["end_tick"] for e in events):
            raise ValueError("Metadata lies outside the exported measure range")
        dynamics = measure_dynamics(part, lanes[0][1]) if include_dynamics else {}
        for idx,bar in enumerate(lanes[0][1]):
            lo, hi = bar["start_tick"], bar["end_tick"]
            measure = element(xml, "measure", number=str(bar["number"]))
            cursor = lo
            local = [e for e in events if lo <= e["tick"] < hi]
            local.extend(dynamics.get(bar["number"], ()))
            local.sort(key=lambda e: e["tick"])
            if idx == 0 and not any(e["tick"] == lo for e in local):
                attributes(measure, [], staves, score["ticks_per_quarter_candidate"])
            for tick, group in groupby(local, key=lambda e:e["tick"]):
                group = list(group)
                metadata = [e for e in group if e["kind"] in ("meter", "key", "tempo")]
                if metadata and tick > cursor:
                    element(element(measure, "forward"), "duration", tick-cursor)
                    cursor = tick
                divisions = score["ticks_per_quarter_candidate"] if idx == 0 and tick == lo else None
                signatures = [e for e in metadata if e["kind"] != "tempo"]
                if signatures or divisions:
                    attributes(measure, signatures, staves, divisions)
                for event in group:
                    if event["kind"] == "tempo":
                        tempo(measure, event)
                    elif event["kind"] in ("dynamic", "start", "stop"):
                        # This writer sets divisions to project ticks per quarter.
                        dynamics_xml(measure, event, tick - cursor)
            for voice, (staff, bars) in enumerate(lanes,1):
                symbols = bars[idx]["symbols"]
                if all(hidden_rest(symbol) for symbol in symbols):
                    continue
                if cursor > lo:
                    element(element(measure, "backup"), "duration", cursor-lo)
                cursor = lo
                for symbol in symbols:
                    if symbol["start_tick"] != cursor:
                        raise ValueError(f"Voice {voice} has a timing gap in {name} measure {idx+1}")
                    if hidden_rest(symbol):
                        forward = element(measure, "forward")
                        element(forward, "duration", symbol["end_tick"] - cursor)
                        element(forward, "voice", voice)
                        element(forward, "staff", staff)
                    else:
                        symbol_xml(measure, symbol, voice, staff, pid)
                    cursor = symbol["end_tick"]
                if cursor != hi:
                    raise ValueError(f"Incomplete measure {idx+1} in {name}")
    ET.indent(root)
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)
