# Phase 1 format evidence and inspection contract

The only source-backed variant in this audit is M01 無可奈何_score.band. All offsets below are decimal bytes within the selected ProjectData. The inspection report hashes those bytes so offsets can be compared within the same revision. The Phase 0 manifest records the reference hashes.

## Selection and raw report

`band2score inspect` reads package-root projectData and Alternatives/<id>/ProjectData candidates, checking their signatures before loading the single recognized binary. This fixture has XML at the root and `23 47 c0 ab` at Alternatives/000/ProjectData. Two binary candidates require further evidence about which alternative is active. ZIP members are read in place. The selected path is package-relative so the directory and its archived copy produce identical JSON.

The report format is `band2score.inspect.v1`. Each record identifies a named header, its file offset, region and sequence IDs, the linked sequence offset, and a candidate payload window. Pitched records include raw note fields and region metadata bytes. Automation records retain their candidate payload losslessly. Grouping by region name gives provisional track associations. A named region, including one labeled Drummer, does not establish an instrument type or a unique track identity.

## Field evidence

| Read | Observation on this project | Interpretation and follow-up |
|---|---|---|
| Region header | 54 occurrences of the supported qeSM signature. Name length is a little-endian 16-bit read at header +52; UTF-8 name follows at +54. | 52 have supported linked sequence headers. Two diagnostics give the unmatched region and search offsets. Three additional linked records have unsupported payload kinds. Keep them visible in inspection. |
| Sequence link | Little-endian 32-bit reads at region +10 and +44 match sequence +10 and +14 respectively. Sequence search is bounded by the next region and the legacy 500-byte window. | Treat these as local links. For the first Melody region (region 36), the sequence begins at 793522 and has ID 42. Saved parser IDs differ between revisions. |
| Pitched records | At sequence +28 the legacy decoder reads a byte length. Starting at +36, it checks 16-byte slots for a 32-byte attack pair. First four bytes are 90 00 00 00 and byte +23 is 89. Tick and duration are little-endian 32-bit reads at +4 and +28. Bytes +11 and +12 give candidate velocity and pitch. | In the first Melody pair the values are tick 38400, duration 480, candidate velocity 80 and pitch 62. All 1,598 accepted parser-snapshot note tuples match on these four fields. Unknown structures remain outside this decoder. |
| Region length and start | At sequence 793522, the old name-relative scaled length gives 50688; the four bytes at sequence −255 give 50880, preserving the low 192 ticks. For Flute at sequence 802691 the two reads give 32440320 and 126720 (factor 256). | Emit the score script's unscaled −255 length and −91 start as candidates. All pitched regions here have zero at the proposed source-offset field (−311). A trimmed or looped source is still needed to establish how the field affects playback. |
| Automation | All 16 saved automation byte strings, including the first 16-byte block, exactly match current bytes starting at sequence +32 for the reported length. The legacy parser instead uses +36 for the same length. | This resolves the observed byte discrepancy on this source. The report labels its +36 window by offset and length. Neither window establishes the semantic start of a control point. Preserve the source and defer interpretation. |
| Global timing | Three candidate tempo sequence signatures occur at 20703, 21708 and 22713. Legacy score code uses 960 ticks per quarter and subtracts 38400 from source ticks. | Report candidate header offsets and legacy timing assumptions. Meter, key, authoritative tempo selection and tick origin across variants remain open. |

## Reproduction

From the repository root, run `PYTHONPATH=src python3 -m unittest discover -s tests -v`. Synthetic cases exercise path selection, malformed records, invalid archives and CLI output. With the local project, parser JSON and raw automation JSON present, the suite also compares exact note tuples, both payload windows, repeated inspection and package/ZIP parity. It skips the local regression when those gitignored assets are absent. Phase 2 can consume the region records and attach source-scoped identities before reconstructing playback.
