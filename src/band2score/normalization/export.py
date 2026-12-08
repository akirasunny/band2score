"""Finalize the graphical spelling policy on a fresh, complete arrangement."""

from collections import defaultdict

from .notation import spell, vocabulary


def resolve_bar(bar, quarter, track, issues):
    symbols = bar["symbols"]
    step = quarter // 16
    adjustable = [s["kind"] == "unresolved" for s in symbols]
    # A straight note can have an exact duration but both edges off grid.
    # Let it shift with the unresolved intervals on either side.
    for i in range(1, len(symbols) - 1):
        s = symbols[i]
        if (s["kind"] == "note" and not s.get("tuplet")
                and symbols[i-1]["kind"] == symbols[i+1]["kind"] == "unresolved"
                and (s["start_tick"] - bar["start_tick"]) % step
                and (s["end_tick"] - s["start_tick"]) % step == 0):
            adjustable[i] = True
    def snap(tick):
        return bar["start_tick"] + ((tick-bar["start_tick"] + step//2)//step)*step

    written = []
    for i, symbol in enumerate(symbols):
        if not adjustable[i]:
            written.append(symbol)
            continue
        if symbol["kind"] == "unresolved" and symbol["reason"] not in ("unspellable_interval", "unspellable_occurrence"):
            raise ValueError(f"Unresolved material in {track} measure {bar['number']}")
        start, end = symbol["start_tick"], symbol["end_tick"]
        a = written[-1]["end_tick"] if written else start
        b = snap(end) if i+1 < len(symbols) and adjustable[i+1] else end
        notes = symbol.get("notes", [])
        if notes and b == a and i+1 < len(symbols) and adjustable[i+1]:
            rest = symbols[i+1]
            if not rest.get("notes") and a + step < rest["end_tick"]:
                b = a + step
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
            pieces[0]["attack"] = start-a + symbol.get("attack", 0)
            pieces[-1]["release"] = end-b + symbol.get("release", 0)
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
