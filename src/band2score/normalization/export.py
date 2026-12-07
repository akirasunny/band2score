"""Finalize the graphical spelling policy on a fresh, complete arrangement."""

from collections import defaultdict

from .notation import spell, vocabulary


def resolve_bar(bar, quarter, track, issues):
    symbols = bar["symbols"]
    step = quarter // 16
    written = []
    for i, symbol in enumerate(symbols):
        if symbol["kind"] != "unresolved":
            written.append(symbol)
            continue
        if symbol["reason"] not in ("unspellable_interval", "unspellable_occurrence"):
            raise ValueError(f"Unresolved material in {track} measure {bar['number']}")
        start, end = symbol["start_tick"], symbol["end_tick"]
        # Move only shared edges of two unresolved spans. Keep supported neighbors fixed.
        def snap(tick):
            return bar["start_tick"] + ((tick-bar["start_tick"] + step//2)//step)*step
        a = snap(start) if i and symbols[i-1]["kind"] == "unresolved" else start
        b = snap(end) if i+1 < len(symbols) and symbols[i+1]["kind"] == "unresolved" else end
        notes = symbol.get("notes", [])
        pieces = spell(a,b,bar,vocabulary(quarter,False),not notes) if b > a else None
        if not pieces:
            raise ValueError(f"No lossless attack-preserving spelling in {track} at tick {start}")
        for piece in pieces:
            piece["kind"] = "note" if notes else "rest"
            if notes:
                piece["notes"] = notes
            else:
                piece["visible"] = symbol.get("visible", True)
        if notes:
            pieces[0]["attack"] = start-a
            pieces[-1]["release"] = end-b
        written.extend(pieces)
        issues.append(dict(track=track, measure=bar["number"], original=[start,end], written=[a,b],
                           occurrences=[n["occurrence"] for n in notes]))
    bar["symbols"] = written


def prepare_export(score):
    """Retain exact playback boundaries while assigning legal written durations."""
    issues = []
    for track, part in score["parts"].items():
        for staff in part["staves"]:
            for voice in staff["voices"]:
                chains = defaultdict(list)
                for bar in voice["measures"]:
                    resolve_bar(bar, score["ticks_per_quarter_candidate"], track, issues)
                    for s in bar["symbols"]:
                        if s["kind"] == "note":
                            key = tuple(tuple(sorted(n["occurrence"].items())) for n in s["notes"])
                            chains[key].append(s)
                for pieces in chains.values():
                    for i,s in enumerate(pieces):
                        s["tie_stop"] = i > 0
                        s["tie_start"] = i+1 < len(pieces)
    return issues
