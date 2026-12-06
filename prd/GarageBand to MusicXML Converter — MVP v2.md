# GarageBand to MusicXML Converter — MVP v2

## Background and objective

Build a lightweight, local-first Python CLI that converts GarageBand `.band` packages or ZIP archives into accurate, readable, editable multi-track MusicXML scores for MuseScore Studio, without requiring a commercial DAW or notation application.

This is now an implementation audit and incremental refactoring project, not a greenfield investigation. Existing experimental scripts have produced user-accepted scores, including generated Drummer percussion. The principal outstanding problem is notation quality, not merely extraction or XML validity. Preserve working behavior before changing it.

## Technical constraints

- Python 3.11+; prefer established libraries such as music21 and mido where appropriate, but do not delegate musical decisions blindly to their exporters.
- Deterministic, local, testable processing; no LLM runtime dependencies, external APIs, databases or frontend frameworks.
- Never modify the source project or overwrite reference fixtures. Handle ZIP paths safely.
- Separate binary decoding, timeline reconstruction, rhythmic normalization, notation normalization and serialization.
- Keep raw data and provenance available for debugging. Never silently fabricate missing metadata or discard notes.

## Phase 0 — Audit existing implementation and establish baselines

Inventory the supplied repository, scripts, projects and reference outputs before implementing anything. Expected experimental scripts in `./phase_0_scripts`, if supplied, include:

- `band_binary_parser.py`
- `band_score_v02.py`
- `fix_arpeggio_tuplets.py`
- `notation_normalization.py`
- `add_drummer.py`

Also inspect any saved parser JSON, timeline JSON and `M01_automation_raw.json`. Do not assume these files are present or that their implementations are correct. Identify duplicated logic, hard-coded offsets, piece-specific patches, implicit assumptions, and dependencies. Record reproducible baseline commands and results; preserve the legacy implementation until replacements pass regression tests.

### Reference fixtures

All fixtures can be found in `./fixtures`. Inspect the following only for this phase.

| Project / reference | User-confirmed status | Regression focus |
|---|---|---|
| 名二子說 v5 | Accepted | Mid-measure key changes, tempo completeness, piano grand staff, Koto bass clef, deleted empty track, rest cleanup |
| 三夢記 v2 | Note correctness accepted; single treble staves requested for Piano and Harp | Region repetition, source offsets, removal of six leading empty measures, tempo relocation, staff overrides |
| 無可奈何 v3_drums | Musical correctness accepted; notation quality rejected | Six pitched parts plus two Drummer parts, tuplets, percussion mapping, timeline preservation; negative notation examples |
| 不繫舟 (if available) | Earlier version exhibited misalignment from measure 73 | Region trimming, source offsets, loop boundaries |

Treat accepted scores as musical reference fixtures, not byte-identical notation targets. Record which properties are user-confirmed and which are merely inferred from earlier experiments. Do not use the rejected notation of 無可奈何 as a visual gold standard.

## Phase 1 — GarageBand binary format audit

Inspect package structure and identify the active project data. In the tested projects, `Alternatives/000/ProjectData` was the relevant file; do not blindly select it for every project variant. Investigate root-level alternatives and report ambiguous selection.

Verify the following previously reported reverse-engineering leads against actual bytes and reference passages:

- Magic bytes `23 47 c0 ab`; candidate `qeSM` region metadata and `qSvE` sequence event structures.
- Track identifiers, names, types, region/source references, record boundaries, endianness, time units and field widths.
- Pitch, onset, duration, velocity, region start, source offset, effective length and loop period.
- Earlier region length decoding reportedly suffered a one-byte offset error (256x scaling); test field alignment and low-bit timing precision explicitly.
- Tempo events (including fractional BPM), meter and key signatures, including changes inside measures.
- Generated Drummer events and generator configuration payloads.
- Automation blocks and their raw payloads.

These are investigation leads, not a universal format specification. Document verified structures, inferred fields, offsets, confidence, sample evidence and unresolved questions separately. Bounds-check reads and validate record counts and references. Exclude audio/vocal tracks by default. Report unsupported structures explicitly.

### Drummer support

Earlier experiments on 無可奈何 reported six regions and 342 candidate generated percussion events, with two resulting percussion parts accepted by the user. Verify these counts and track associations against the actual source and scripts; do not hard-code them. Generated note events may coexist with generator configuration (complexity, intensity, fills, kit settings and seeds). Extract cached/generated events through the shared sequence decoder when available; do not attempt to recreate the proprietary Drummer engine. Preserve raw MIDI note numbers and velocities. Treat General MIDI mapping as a provisional fallback, not proof of Apple kit mappings (especially note 33). Prefer verified kit mappings; report unknown instruments and provide explicit include/exclude and mapping overrides. If no reliable generated events exist, warn and skip the affected track only when the user permits partial output.

### Automation extraction (experimental, optional)

The target user draws volume automation curves rather than relying primarily on note velocity for dynamics. Earlier experiments reported 16 automation blocks, eight non-empty, in 無可奈何. Recheck these observations. Preserve raw payloads losslessly with offsets, candidate track/parameter identifiers and provenance. Where verified, decode control-point times, values, units and interpolation. Do not invent dB values or assign uncertain points to tracks. Export automation separately as JSON; incomplete decoding must not block ordinary score conversion. Do not generate dynamics, hairpins or playback expression from automation in this MVP. Future phrase-level dynamics analysis should be an optional independent module.

## Phase 2 — Intermediate representations and timeline reconstruction

Maintain distinct representations:

1. Raw project records: source offsets, identifiers, original event fields and diagnostics.
2. Reconstructed musical timeline: Project, Track, Region, NoteEvent, PercussionEvent, TempoEvent, TimeSignatureEvent, KeySignatureEvent and optional AutomationEvent/RawAutomationBlock.
3. Notation model: quantized events, chords, voices, staves, tuplets, rests, ties, beams and directions.

Use integer ticks or exact rational beat values; avoid floating-point timing drift. Preserve raw events separately from all transformed events. Maintain source-to-output event provenance and an explicit transformation log.

Resolve source references, trimming, source offsets and loop repetitions before quantization. Clip events to the effective playback interval according to verified semantics; test partial loops, reused sources, boundary notes and overlapping regions. Do not infer repetitions from identical musical content alone or automatically insert repeat barlines.

Support explicit leading-measure cropping and optional empty-leading-measure detection. Shift every part and tempo/key/meter event consistently; carry the effective metadata at the crop boundary into the new first measure. Preserve measure numbering and mid-measure changes correctly.

## Phase 3 — Rhythmic normalization

Operate on the reconstructed timeline, not on already serialized MusicXML.

- Default to a configurable sixteenth-note binary grid, with local adaptation to eighths, shorter meaningful subdivisions and ternary grids.
- Detect tuplets before ordinary quantization. Compare candidate grids using onset/duration error, musical context and notation complexity; do not force all events onto a single grid.
- Preserve continuous sixteenth-note triplets (three notes per eighth-note span, six per quarter-note beat). In 無可奈何, measures 67–75 and 85 of Arpeggios are explicit user-confirmed test passages; do not assume every measure is fully occupied.
- Normalize onsets and durations separately; distinguish humanization, articulation gaps, sustained notes and genuine repeated attacks. Never merge distinct attacks into a sustained note merely because pitches match.
- Preserve meaningful short notes and rhythmic contrasts. Do not convert short notes to grace notes without evidence or explicit policy.
- Use tolerances and report significant timing changes, clipping, duplicate removal and collisions. Keep raw timing available for optional MIDI export.
- For percussion, normalize attacks with instrument-aware duration policy; avoid treating MIDI gate length as a pitched sustain. Preserve flams, rolls and meaningful offsets when supported; report ambiguous collisions.

## Phase 4 — Notation normalization

This is a separate musical spelling stage, not another quantization pass. Its output should be a notation-ready model consumed by a simple serializer.

### Durations, ties, rests and beams

- Spell sustained notes using conventional durations and dots; split only when measure boundaries or meter-aware beat grouping require it. Do not turn a long note into a chain of tied eighths or sixteenths merely to fill a grid.
- Preserve genuine reattacks. Tie only contiguous fragments of the same sustained event and validate matching tie endpoints.
- Use meter-aware duration decomposition and beaming, including correct grouping for tuplets and compound meter. Prefer readable beat structure over minimizing symbol count alone.
- Combine rests according to meter; use full-measure rests for empty measures. Avoid tiny residual rests caused by quantization and duplicated visible rests in parallel voices.
- Use invisible rests or appropriate timeline movement only when necessary, preserving exact voice timing. Validate their behavior in MuseScore.
- Encode actual tuplets with correct time modification, start/stop groups and beams; do not approximate them using binary durations.

### Chords, voices and staff assignment

- Aggregate compatible simultaneous notes into chords without changing their musical meaning. Preserve independently sustained notes and genuinely independent melodic lines.
- Minimize voices; avoid redundant voices created solely by timing artifacts. Do not merge unrelated lines to reduce voice count.
- Preserve separate instrument tracks as separate parts. Choose single staff or grand staff based on range, texture and user overrides, not instrument name alone.
- For grand staff, consider phrase continuity, chord shape, hand span and ledger lines; do not split every note at middle C. Staff assignment must not transpose pitches.
- Support explicit per-track clef/staff overrides: e.g. Piano2 grand staff and Koto bass clef in 名二子說; Piano and Harp single treble staff in 三夢記.
- Omit deleted tracks and optionally omit genuinely empty tracks, with diagnostics; do not confuse a deleted track with a temporarily silent one.

### Percussion notation

- Use separate unpitched percussion parts, percussion clefs, instrument identifiers, display positions and appropriate noteheads (e.g. cross noteheads for cymbals where conventional).
- Preserve instrument mapping and MIDI playback metadata; MusicXML MIDI unpitched values are one-based, unlike raw MIDI note numbers.
- Aggregate simultaneous compatible hits; use independent stem/voice groups for upper/lower limbs where musically appropriate, without redundant rests.
- Allow a percussion-only append operation on an existing MusicXML score; verify all original parts and existing directions remain unchanged.

### Key, meter and tempo

- Preserve verified metadata and accept explicit overrides when source decoding is uncertain. Do not silently assume a key from pitch distribution.
- Apply key-aware enharmonic spelling without changing sounding pitch. Support mid-measure key changes (e.g. 名二子說 measures 87 and 88 halfway through each measure).
- Preserve every verified tempo event, including fractional BPM and gradual changes, at its exact musical position. Distinguish playback tempo from visible metronome marks; avoid cluttering the score with intermediate ramp values.
- Do not infer or display ritardando/crescendo text without a documented policy or user input.

## Phase 5 — MusicXML export

Serialize the notation-ready model into valid MusicXML importable by MuseScore Studio. Keep musical decision-making out of the exporter. Preserve part names, alignment, clefs, staff counts, meter, key, tempo, chord/voice structure and percussion mappings. Choose divisions sufficient to represent rational durations exactly, including tuplets. Validate measure durations, backup/forward offsets, chords, tie pairing, tuplet grouping and instrument references. Support optional standard MIDI export for debugging raw/reconstructed events, not as a required intermediate. Provide optional JSON exports for raw and reconstructed events and automation.

## CLI interface

Illustrative interface; finalize names during the architecture review:

```bash
band2score inspect "project.band.zip" --output inspection.json
band2score convert "project.band" --output score.musicxml
band2score convert "project.band.zip" --output score.musicxml \
  --quantize 1/16 --start-measure 7 --include-tracks "Melody,Piano,Bass"
band2score convert "project.band.zip" --output score.musicxml \
  --config score-config.json --automation-output automation.json
```

Support track selection, explicit Drummer inclusion/exclusion, staff/clef and key overrides, configurable quantization, crop position, and diagnostics. A config file should support per-track and per-passage overrides without hard-coding song names into production code. `inspect` reports discovered tracks, region/source links, event counts, metadata, automation and unsupported structures. Provide clear errors for invalid archives, malformed data, unsupported variants and missing events. Partial output must be explicit and list omitted tracks.

## Testing and acceptance criteria

Test each layer independently, then run end-to-end regression fixtures. Use small synthetic cases alongside real projects. Do not conflate a successful XML parse with musical or visual correctness.

### A. Extraction and timeline correctness

- Compare pitches, onsets, durations, velocities and percussion IDs against verified raw references where available; compare musical timelines against accepted scores with documented quantization tolerances.
- Test source reuse, loops, trimming, offsets, boundary clipping, field alignment and malformed input.
- Verify all tempo events and metadata, including cropping and mid-measure changes.
- Track every event through normalization; no unexpected notes, silent losses or pitch changes.
- Verify both Drummer parts and their attacks against the accepted reference; test unknown mappings and absent generated events.
- Verify raw automation payload preservation; decoded fields require separate evidence.

### B. Notation quality

- Assert conventional duration spelling, beat-aware rests and beams, valid ties and tuplets, and minimal necessary voices.
- Test a sustained note spanning multiple subdivisions versus repeated same-pitch attacks; they must remain distinguishable.
- Negative regressions: 名二子說 measure 92 Piano2 redundant rest clusters; 無可奈何 measures 17–20 and 21 onward excessive same-note ties; measures 81–82 fragmented rhythms and poor beaming.
- Preserve the accepted triplet passages in 無可奈何 measures 67–75 and 85.
- Test staff overrides, phrase continuity, empty measures, and percussion noteheads/voices.
- Track diagnostic metrics (unnecessary ties, short residual rests, redundant voices, excessive ledger lines) as review aids, not universal pass/fail thresholds.

### C. Integration and visual acceptance

- Validate MusicXML structure and exact timeline alignment across all parts.
- Import into MuseScore Studio and render representative passages when available. Record application version and actual results; if unavailable, mark visual validation pending rather than claiming it passed.
- Compare representative pages against user-approved references and request human review for musical readability. A score is not accepted solely because tests are green.
- Verify percussion append mode leaves existing parts unchanged.
- Run repeated conversions with identical inputs/configuration and verify deterministic results.

## Deliverables

- Installable Python CLI and modular source code.
- Automated unit, integration and regression tests with documented fixtures and expected outcomes.
- README with installation, usage, configuration and troubleshooting.
- Binary format investigation documentation distinguishing verified facts from hypotheses.
- Diagnostic reports, intermediate JSON schema and documented transformation policies.
- Documented limitations, supported format variants and deferred features.

## Development workflow

Before writing production code:

1. Inspect the supplied implementation, projects and reference outputs; inventory missing inputs.
2. Produce an audit report and reproducible baseline, identifying what is actually verified versus previously reported.
3. Propose module boundaries, data contracts, regression tests and a migration plan that preserves working extraction.
4. Identify assumptions, risks and unresolved format details; prioritize notation normalization without destabilizing the parser.
5. Wait for approval before implementation.

Implement incrementally. Establish extraction/timeline baselines first, then refactor rhythmic and notation normalization, then serialization and percussion integration. Keep automation extraction optional and independent. Do not overengineer the MVP or rewrite working components without evidence. Persist implementation and tests, not just generated scores. Prioritize correctness, readability, maintainability and reproducibility.
