"""Merge metadata on the original clock and crop all timeline positions together."""

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP


def override_events(values):
    if not isinstance(values, list):
        raise ValueError("Metadata overrides must be a JSON array")
    events = []
    seen = set()
    fields = dict(tempo=["bpm"], meter=["beats", "beat_type"], key=["tonic", "mode"])
    for index, item in enumerate(values):
        if not isinstance(item, dict) or type(item.get("tick")) is not int or item["tick"] < 0:
            raise ValueError(f"Invalid override tick at index {index}")
        kind = item.get("kind")
        if not isinstance(kind, str) or kind not in fields or set(item) != {"kind", "tick", *fields[kind]}:
            raise ValueError(f"Invalid override fields at index {index}")
        event = dict(item, source="override", override_index=index)
        if kind == "tempo":
            try:
                bpm = Decimal(str(item["bpm"]))
            except InvalidOperation as error:
                raise ValueError("Invalid override BPM") from error
            if not bpm.is_finite() or bpm <= 0:
                raise ValueError("Override BPM must be finite and positive")
            event["bpm"] = int(bpm.to_integral_value(rounding=ROUND_HALF_UP))
            if event["bpm"] == 0:
                raise ValueError("Override tempo rounds to zero BPM")
        elif kind == "meter":
            beats, unit = item["beats"], item["beat_type"]
            if type(beats) is not int or beats <= 0 or type(unit) is not int or unit <= 0 or unit & (unit - 1):
                raise ValueError("Invalid override meter")
        elif (not isinstance(item["tonic"], str) or item["tonic"] not in
              ("C", "C#", "Db", "D", "D#", "Eb", "E", "Fb", "E#", "F", "F#", "Gb", "G", "G#", "Ab",
               "A", "A#", "Bb", "B", "Cb", "B#") or item["mode"] not in ("major", "minor")):
            raise ValueError("Invalid override key")
        key = (item["tick"], kind)
        if key in seen:
            raise ValueError(f"Duplicate override at {key}")
        seen.add(key)
        events.append(event)
    return events


def measure_boundary(metadata, quarter, *, measure=None, first_tick=None):
    """Locate an explicit measure, or the measure containing first_tick, in meter-map segments."""
    number = 1
    start = 0
    if measure == 1 or first_tick == 0:
        return number, start
    meters = [e for e in metadata if e["kind"] == "meter"]
    if not meters or meters[0]["tick"] != 0:
        raise ValueError("Crop requires an opening meter; supply a meter override at tick 0")
    for index, meter in enumerate(meters):
        width, remainder = divmod(quarter * 4 * meter["beats"], meter["beat_type"])
        if remainder or not width:
            raise ValueError("Measure boundary is not representable in integer ticks")
        count = measure - number if measure is not None else (first_tick - start) // width
        target = start + count * width
        if index + 1 == len(meters):
            return number + count, target
        change = meters[index + 1]["tick"]
        search_end = target if measure is not None else first_tick
        if search_end < change:
            return number + count, target
        bars, partial = divmod(change - start, width)
        if partial:
            raise ValueError(f"Ambiguous measure numbering at off-bar meter change {change}")
        start, number = change, number + bars
    raise ValueError("Incomplete meter map")


def apply_metadata(timeline, report, overrides, start_measure, auto_crop):
    source = report.get("metadata", {})
    log = list(source.get("diagnostics", []))
    merged = {(e["tick"], e["kind"]): e for e in source.get("events", [])}
    for event in override_events(overrides):
        key = (event["tick"], event["kind"])
        if key in merged:
            log.append(dict(reason="metadata_overridden", original=merged[key], override_index=event["override_index"]))
        merged[key] = event
    metadata = [merged[key] for key in sorted(merged)]
    timeline["metadata"] = metadata
    timeline["metadata_diagnostics"] = log
    if start_measure is not None and (start_measure < 1 or auto_crop):
        raise ValueError("Choose a positive start measure or automatic cropping")
    if start_measure is None and not auto_crop:
        return timeline
    if auto_crop:
        blockers = [r["offset"] for r in report["records"] if r["kind"] == "drummer_candidate"]
        blockers.extend(d["region_offset"] for d in timeline["diagnostics"] if "unplaced_note_offsets" in d)
        # Unclassified records cannot establish silence.
        blockers.extend(r["offset"] for r in report["records"] if r["kind"] == "unsupported")
        if blockers or report["warnings"]:
            raise ValueError(f"Cannot infer empty measures with unresolved playback (region offsets {blockers}, "
                             f"inspection warnings {report['warnings']}); use --start-measure")
        first = min((e["onset_tick"] for e in timeline["events"]), default=0)
        number, cut = measure_boundary(metadata, timeline["ticks_per_quarter_candidate"], first_tick=first)
    else:
        number, cut = measure_boundary(metadata, timeline["ticks_per_quarter_candidate"], measure=start_measure)
    timeline["crop"] = dict(original_start_measure=number, original_start_tick=cut, automatic=auto_crop)
    if cut == 0:
        return timeline
    surviving = []
    for event in timeline["events"]:
        if event["onset_tick"] < cut:
            identity = {k: event[k] for k in ("note_offset", "sequence_offset", "region_offset", "iteration")}
            reason = "cropped_out" if event["end_tick"] <= cut else "clipped_at_crop"
            timeline["diagnostics"].append(dict(identity, reason=reason, original_onset_tick=event["onset_tick"],
                                                original_end_tick=event["end_tick"]))
        if event["end_tick"] > cut:
            surviving.append(dict(event, onset_tick=max(0, event["onset_tick"] - cut), end_tick=event["end_tick"] - cut))
    timeline["events"] = surviving
    for region in timeline["regions"]:
        region["start_ticks"] -= cut
    active = {}
    later = []
    for event in metadata:
        shifted = dict(event, tick=max(0, event["tick"] - cut), original_tick=event["tick"])
        if event["tick"] <= cut:
            active[event["kind"]] = shifted
        else:
            later.append(shifted)
    timeline["metadata"] = [active[k] for k in sorted(active)] + later
    return timeline
