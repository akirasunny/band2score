# Dynamics extraction and engraving implementation plan

This plan implements [Dynamics Extraction and Engraving](<Dynamics Extraction and Engraving.md>) in the existing inspect and convert pipeline. The first milestone is a verified track-volume curve. The musical acceptance target is a readable, editable part whose markings follow that curve across sustains, rests and score boundaries.

## Investigation on the current dev checkout

- **Binary evidence.** I compared all 16 blocks in the raw automation snapshot with the selected `Alternatives/000/ProjectData` in the dynamics reference package (SHA-256 `351641056bdc9ee68aa6ce415ae2f3fcdd98a0779f6baf5193eedb07c1e4e4b7`). Every saved payload matches at current sequence offset +32 for its recorded length. The saved sequence offsets are all 1,473 bytes later than the current ones. Both `phase_0_scripts/band_binary_parser.py` and the package decoder expose a window at +36. The same 16-byte stride therefore puts each field four bytes earlier in the package view. Keep the existing raw inspect contract and document the coordinate system of every decoded field.
- **Identity.** In all 16 blocks the snapshot field named `sequence_id` is the package decoder’s `region_id`. For example, snapshot 16 corresponds to region 16, sequence 68. All 16 one-byte owner candidates used by the experiment agree with the four-byte value at sequence −111 on this project. The package already resolves pitched header IDs against instrument environment objects and disambiguates repeated display names. Automation and Drummer need their own ownership checks. A region label or a single matching low byte is insufficient.
- **Point interpretation.** In the +32 view the experiment reads little-endian bytes [6,12) as time divided by 2¹⁶, subtracts 38,400 ticks, and reads [12,16) as value divided by 2²⁴. It accepts byte 4 equal to 0xB0 and omits the last cell. Eight blocks contain candidate points. All 16 end with a 0xF1 candidate terminator. Both 0x00 and 0x20 occur at byte 5 of 0xB0 cells. The bytes establish two patterns, but their parameter or interpolation semantics still need evidence. The experiment linearly interpolates and extends the nearest endpoint outside the point range.
- **Musical baseline.** The JSON totals agree with the v3 dynamics MusicXML fixture. Flute and Strings dominate the result, while Piano has one level and no wedges. The draft uses fixed 3,840-tick measures, merges sounding gaps up to 120 ticks, skips spans with competing source owners, and puts all two-staff marks below staff 2. Its event list is a passage-level comparison aid. Source ownership, rest handling, changing meters and current staff overrides can justify differences.

| Legacy part | Melody | Flute | Strings | Piano | Guzheng | Arpeggios | Drummer | Drummer - Pop Songwriter |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Dynamics | 0 | 23 | 23 | 1 | 3 | 4 | 0 | 2 |
| Hairpins | 0 | 16 | 13 | 0 | 1 | 2 | 0 | 1 |

## Delivery phases and verification

### 1. Decode verified volume records and resolve their owners

Extend `parser/decoder.py` and raw inspection additively. Reconcile the two payload windows by region ID, current sequence header and length. Walk bounded records, recognize terminal cells explicitly and retain exact integer fields, byte offsets, source hash, region/sequence IDs, owner and classification evidence. Cross-check the full owner with pitched and percussion records, including owners with no exported part. Preserve multiple blocks per owner until their relationship is known.

Check sample times and values against visible GarageBand automation anchors. Compare a volume edit, a step, a ramp and a non-volume edit on an otherwise identical track if existing projects cannot discriminate the patterns. Test empty, truncated, unknown and mixed blocks, duplicate names and IDs above 255. **Exit:** reconcile every reference block and demonstrate an independently identifiable volume lane, owner and clock. Leave unverified lanes available in inspect with a reason and omit their engraving.

### 2. Place curves on the shared timeline and apply cropping

Extend `timeline/placement.py` and the crop path in `timeline/metadata.py`. Retain raw points and derive a per-track ordered curve in exact project time. Establish whether each supported lane uses project or region-local time by checking a trimmed region and a loop with multiple iterations. Place project automation once. Apply source offsets, repetitions and partial-loop clipping only to verified region-local lanes. Resolve same-tick points using evidenced ordering or report an ambiguous transition.

Evaluate effective state at the original crop tick before shifting. Use the same cut for curves, notes and percussion. Carry an in-progress ramp to its remaining endpoint. Define behavior before the first anchor and after the last from source evidence. **Exit:** check exact point positions and boundary values for offsets, partial loops, two independent tracks, manual crop, automatic crop and a crop through a sustained ramp. Timeline inspection exposes the normalized curve and its source references.

### 3. Interpret dynamics against sounding intervals

Add a dynamics interpreter in `normalization/` independent of rhythm quantization and notation spelling. Use placed note intervals across all voices, and the existing percussion part timing for included drums. Combine overlapping sustains, carry state through silence and emit its effective level on re-entry when needed. Preserve audible changes during a held note. Respect explicit steps and direction reversals when simplifying by vertical value error. Consolidate adjacent same-direction ramps only when their joining point has no musical significance.

Centralize the draft’s candidate defaults: error 4, minimum change 10 (the draft includes exactly 10), level boundaries 15/35/55/75/95/115 with equality entering the higher level, ordered from ppp through ff. Derive the sixteenth grid as quarter/4 and initially test quarter/2 for the minimum ramp duration, reproducing 240 and 480 ticks at 960 PPQ. Check this quarter-based interpretation of “half a beat” in compound meter before settling the default. Quantize within sounding and export bounds. Emit a level for a step or short transition, and bracket a significant gradual change with effective start/end levels and a paired wedge. If snapping collapses a meaningful ramp, retain distinct representable positions within the audible interval where possible. Otherwise emit the level change and record the decision.

**Exit:** table-driven cases cover constant volume, step up/down, linear and multi-point ramps in both directions, peaks, jitter, equality at thresholds, repeated levels, same-tick collisions, short ramps, rests and sustained notes. Inspect decisions include source points, interpreted positions and reasons for suppression.

### 4. Attach directions to arranged parts

Carry interpreted events through `cli.py` to the arranged part model and expose them in inspection. Assign each mark to a part once using its resolved owner. After staff overrides, choose placement for single staff, grand staff and percussion. Start the grand-staff comparison with the draft’s below-staff-2 placement and compare a between-staves position in MuseScore. Give each wedge a stable pair identity and order coincident events as stop, discrete level, start.

**Exit:** inspect a two-voice grand staff, two similarly named parts and both Drummer parts. Verify one set of directions per intended part, paired wedges and identical underlying note, voice and staff assignments. Use the same part-direction representation for newly appended drum parts when applicable.

### 5. Serialize at exact measure positions

Extend `musicxml/writer.py` to emit native direction-type/dynamics and direction-type/wedge elements. Use each arranged bar’s actual start/end and effective divisions. Emit offsets relative to a known measure cursor, accounting for metadata forwards/backups. Use the following bar for a shared boundary and handle a wedge ending at the final barline explicitly. Serialize the same wedge number at both endpoints across measures.

**Exit:** parse the output back to absolute ticks and compare every level and endpoint with the arranged model. Cover meter changes, mid-measure keys, tempo at the same tick, multiple voices and cross-bar wedges. Verify valid pairs, positive durations, no unintended overlaps and balanced measures. Check that append preserves every original part and direction.

### 6. Run project regressions and review the score

Run the MVP suite and new synthetic cases, including a project without volume automation. Compare current exports with and without dynamics semantically for pitches, attacks, durations, ties, voices, staves, drums, tempo, meter and keys. Require identical musical output on the no-automation case. Keep synthetic coverage runnable without local project assets.

For the dynamics reference, compare per-part events by musical position and type against both the experiment JSON and the saved v3 dynamics score (56 levels, 22 crescendos, 11 diminuendos). Review discrepancies by passage, especially Flute, Strings, the two Guzheng owners and the two Drummer parts. For the five-key fixture run the existing five-key regression with its measure-based overrides and its measure-88 crop. Confirm all five key positions in full exports and the carried and mid-bar keys after cropping.

**Exit:** open representative full and cropped exports in MuseScore Studio, edit a level and a cross-bar hairpin, and review placement on a grand staff, across a rest and over a sustained note. Record version, passages, visible differences and musician review outcome. Complete the inspection and usage documentation with verified defaults and supported source variants.
