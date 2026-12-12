"""Inspect the bounded 16-byte automation cells seen in GarageBand ProjectData."""

TERMINATOR = bytes.fromhex("f1000000ffffff3f0000000000000000")


def inspect_cells(data, begin, end, origin, declared_length):
    cells = []
    diagnostics = []
    complete = declared_length == end - begin and declared_length % 16 == 0
    if not complete:
        diagnostics.append(dict(offset=begin, reason="invalid_payload_length",
                                declared_length=declared_length, available_length=end - begin))
    terminated = False
    for at in range(begin, end - 15, 16):
        raw = data[at:at + 16]
        cell = dict(offset=at)
        if terminated:
            cell["kind"] = "after_terminator"
        elif raw == TERMINATOR:
            cell["kind"] = "terminator"
            terminated = True
        elif raw[0] == 0xb0:
            raw_time = int.from_bytes(raw[2:8], "little")
            raw_value = int.from_bytes(raw[8:12], "little")
            cell.update(kind="volume", variant=raw[1], raw_time=raw_time, raw_value=raw_value,
                        parameter=int.from_bytes(raw[12:15], "little"), flags=raw[15])
            if cell["parameter"] != 7:
                cell["kind"] = "unknown_parameter"
            elif raw[1] not in (0, 32) or raw[15] not in (0, 1, 64, 65):
                cell["kind"] = "unknown_variant"
            elif raw_value >= 128 << 24:
                cell["kind"] = "value_out_of_range"
            else:
                cell.update(project_tick_candidate=raw_time / 65536 - origin, value=raw_value / 2**24)
        else:
            cell["kind"] = "unknown_record"
        if cell["kind"] not in ("terminator", "volume"):
            diagnostics.append(dict(offset=at, reason=cell["kind"]))
        cells.append(cell)
    if not terminated:
        diagnostics.append(dict(offset=end, reason="missing_terminator"))
    return dict(cells=cells, diagnostics=diagnostics)
