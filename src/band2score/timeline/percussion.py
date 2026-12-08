"""Place cached percussion attacks using the window evidenced by the legacy append script."""


def percussion_timeline(records, clock):
    regions = []
    events = []
    diagnostics = []
    earliest = -(clock["ticks_per_quarter"] // 8)
    for record in records:
        if record["kind"] != "drummer_candidate":
            continue
        context = dict(track_name_candidate=record["name"], region_offset=record["offset"],
                       sequence_offset=record["sequence_offset"], region_id=record["region_id"],
                       sequence_id=record["sequence_id"])
        if "owner_id_candidate" in record:
            context["track_id"] = record["owner_id_candidate"]
        timing = record.get("timing_candidates")
        hits = record.get("cached_hits", [])
        flag = record.get("playback_flag_candidate")
        regions.append(dict(context, timing_candidates=timing, playback_flag_candidate=flag, cached_count=len(hits)))
        if not hits:
            reason = "missing_cached_hits"
        elif timing is None:
            reason = "missing_region_timing"
        elif flag not in (1, 4, 133):
            reason = "unsupported_percussion_playback_flag"
        else:
            reason = None
        if reason:
            diagnostics.append(dict(context, reason=reason, unplaced_offsets=[h["offset"] for h in hits]))
            continue
        for hit in hits:
            relative = hit["source_tick"] - clock["source_origin_ticks"] - timing["source_offset_ticks"]
            event = dict(context, note_offset=hit["offset"], source_tick=hit["source_tick"],
                         source_duration_ticks=hit["duration_ticks"], midi_note=hit["pitch"],
                         velocity_candidate=hit["velocity_candidate"], relative_tick=relative)
            if not earliest <= relative < timing["length_ticks"]:
                diagnostics.append(dict(event, reason="outside_playback_window"))
                continue
            onset = timing["start_ticks"] + max(relative, 0)
            events.append(dict(event, onset_tick=onset, original_project_tick=onset))
            if relative < 0:
                diagnostics.append(dict(event, reason="early_attack_at_region_start", adjustment_ticks=-relative))
    events.sort(key=lambda e: (e["onset_tick"], e["region_offset"], e["note_offset"]))
    return dict(regions=regions, events=events, diagnostics=diagnostics)
