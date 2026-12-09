"""Place track-volume samples on the project clock and carry their state across a crop."""

from bisect import bisect_left
from collections import defaultdict
from itertools import groupby
from operator import itemgetter


def curve_points(record, cut, diagnostics):
    cells = [cell for cell in record["automation"]["cells"] if cell["kind"] == "volume"]
    cells.sort(key=itemgetter("project_tick_candidate"))
    points = []
    for tick, group in groupby(cells, itemgetter("project_tick_candidate")):
        samples = list(group)
        offsets = [c["offset"] for c in samples]
        values = {c["value"] for c in samples}
        value = samples[0]["value"]
        if len(values) > 1:
            diagnostics.append(dict(reason="conflicting_volume_at_tick", original_tick=tick,
                                    track_id=record["track_id"], source_offsets=offsets))
            value = None
        points.append(dict(tick=tick - cut, original_tick=tick, value=value, source_offsets=offsets))

    first = bisect_left(points, 0, key=itemgetter("tick"))
    if first == 0 or (first < len(points) and points[first]["tick"] == 0):
        return points[first:]

    left = points[first - 1]
    value = left["value"]
    sources = left["source_offsets"]
    method = "held"
    if first < len(points):
        right = points[first]
        method = "interpolated"
        sources = sources + right["source_offsets"]
        if value is not None and right["value"] is not None:
            fraction = -left["tick"] / (right["tick"] - left["tick"])
            value += fraction * (right["value"] - value)
        else:
            value = None
    boundary = dict(tick=0, original_tick=cut, value=value, source_offsets=sources,
                    boundary_state=method if value is not None else "ambiguous")
    return [boundary, *points[first:]]


def volume_timeline(records, cut):
    by_owner = defaultdict(list)
    diagnostics = []
    for record in records:
        if record["kind"] != "automation":
            continue
        lane = record.get("automation")
        if lane is None:
            diagnostics.append(dict(region_offset=record["offset"], reason="undecoded_automation"))
            continue
        diagnostics.extend(dict(issue, region_offset=record["offset"]) for issue in lane["diagnostics"])
        if "track_id" in record and any(c["kind"] != "terminator" for c in lane["cells"]):
            by_owner[record["track_id"]].append(record)

    curves = []
    for owner, blocks in sorted(by_owner.items()):
        if len(blocks) > 1:
            diagnostics.append(dict(reason="ambiguous_volume_blocks", track_id=owner,
                                    region_offsets=[r["offset"] for r in blocks]))
            continue
        record, = blocks
        if record["automation"]["diagnostics"]:
            continue
        curves.append(dict(track_id=owner, track_name=record["track_name"],
                           region_offset=record["offset"], region_id=record["region_id"],
                           sequence_offset=record["sequence_offset"], sequence_id=record["sequence_id"],
                           points=curve_points(record, cut, diagnostics)))
    return dict(curves=curves, diagnostics=diagnostics)
