# Phase 2 pitched timeline

Use `band2score inspect PROJECT --timeline` to write a timeline to stdout. Add `-o NEW_FILE` to save it. Default inspection continues to emit raw records. Both forms identify the selected ProjectData by relative path and SHA-256.

## Timing and provenance

The report format is `band2score.timeline.v1`. Project onset and end are integers on the Phase 1 candidate clock (960 ticks per quarter for the baseline). Each sounded interval includes its onset and excludes its end. Compute the source window start as the candidate source origin (38400 on the baseline) plus the region's source offset. Intersect the raw note interval with the playback window, then translate the surviving interval to the region's project start. A note ending at the window start or beginning at the window end contributes zero ticks. No quantization occurs.

`regions` identifies placed region instances and their linked source records. `events` identifies each occurrence by the report's project hash and the region offset, note offset and zero-based iteration. Sequence offsets resolve to the original decoded sequence. Repeated pitches and overlapping regions keep their separate occurrences. Track names remain candidates. The stable output order is onset, region offset, iteration and note offset.

`diagnostics` lists clipped start/end lengths, notes outside the playback window and unplaced pitched regions with their note offsets. Check these entries before using a timeline for scoring. `inspection_warnings` carries the decoder's warnings, including sequence-reference mismatches. The pitched timeline excludes Drummer, automation and unsupported records. Raw inspection provides their inventory. Authoritative track identity and deletion status remain unresolved.

## Supported placements and evidence

The current binary adapter handles embedded pitched sequences with the Phase 0 timing fields. It reads the byte at sequence offset −188 as a candidate playback flag. In the supplied project, 23 regions have value 4 and four have value 5. Both reproduce ordinary placement. The legacy script flags 22 for loop handling; the adapter reports an unresolved loop period for that value. Other unknown flags or missing timing fields also produce diagnostics.

The placement function accepts multiple region instances linked to an explicit source and can repeat a source window with a supplied positive period. Each iteration begins at the region's specified source offset and is clipped to its own window; a shorter final iteration ends at the region boundary. Synthetic tests exercise that convention. GarageBand's binary fields for loop period, loop origin and external source references still require original trimmed, reused or looped regions with verified playback. The adapter does not infer those fields from musical similarity.

## Regression result

The local 無可奈何 project has 1,598 pitched source records in 27 regions. It yields 1,596 sounding events, with two notes entirely outside their windows and one clipped sounding event. The integration test compares the multiset of track name, project onset, project end and pitch against the legacy extractor before rounding or chord grouping. Directory, ZIP and repeated directory runs produce byte-identical JSON. All source offsets on this project are zero. Nonzero source offsets, exact boundaries, partial final loops and shared-source overlaps are covered by synthetic tests. The real-project regression requires the gitignored project and legacy scripts.
