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


def symbol_xml(measure, s, voice, staff):
    for i, member in enumerate(s.get("notes", [None])):
        attrs = {} if s.get("visible", True) else {"print-object": "no"}
        for key in ("attack", "release"):
            if s.get(key):
                attrs[key] = str(s[key])
        note = element(measure, "note", **attrs)
        if i:
            element(note, "chord")
        if member:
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


def serialize(score):
    root = ET.Element("score-partwise", version="4.0")
    listing = element(root, "part-list")
    if not score["parts"]:
        raise ValueError("No pitched parts to export")
    for number, (name, part) in enumerate(score["parts"].items(), 1):
        pid = f"P{number}"
        element(element(listing, "score-part", id=pid), "part-name", name)
        xml = element(root, "part", id=pid)
        staves = part["staves"]
        lanes = [(n,v["measures"]) for n,staff in enumerate(staves,1) for v in staff["voices"]]
        events = [e for e in score["metadata"] if e["kind"] in ("meter","key")]
        if number == 1:
            events += score["tempo_directions"]
        events.sort(key=lambda e:e["tick"])
        if not lanes[0][1]:
            raise ValueError("No pitched measures to export")
        if any(e["tick"] < 0 or e["tick"] >= lanes[0][1][-1]["end_tick"] for e in events):
            raise ValueError("Metadata lies outside the exported measure range")
        for idx,bar in enumerate(lanes[0][1]):
            lo, hi = bar["start_tick"], bar["end_tick"]
            measure = element(xml, "measure", number=str(bar["number"]))
            cursor = lo
            local = [e for e in events if lo <= e["tick"] < hi]
            if idx == 0 and not any(e["tick"] == lo for e in local):
                attributes(measure, [], staves, score["ticks_per_quarter_candidate"])
            for tick, group in groupby(local, key=lambda e:e["tick"]):
                if tick > cursor:
                    element(element(measure, "forward"), "duration", tick-cursor)
                cursor = tick
                group = list(group)
                divisions = score["ticks_per_quarter_candidate"] if idx == 0 and tick == lo else None
                signatures = [e for e in group if e["kind"] != "tempo"]
                if signatures or divisions:
                    attributes(measure, signatures, staves, divisions)
                for event in group:
                    if event["kind"] == "tempo":
                        tempo(measure, event)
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
                        symbol_xml(measure, symbol, voice, staff)
                    cursor = symbol["end_tick"]
                if cursor != hi:
                    raise ValueError(f"Incomplete measure {idx+1} in {name}")
    ET.indent(root)
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)
