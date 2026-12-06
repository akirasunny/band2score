# band2score implementation plan

## Scope and starting evidence

Ship a local, deterministic Python 3.11+ CLI that inspects a GarageBand package or ZIP and produces editable multi-part MusicXML. Preserve accepted attacks, pitches and timeline placement while improving what a player reads on the page. Keep the legacy scripts and references read-only. Production implementation starts after review of the audit, baseline and contracts.

The following observations come from inspecting the supplied files. Snapshot counts describe saved output and still need independent verification against project bytes.

| Input | Observed baseline | Regression use |
|---|---|---|
| 名二子說 v5 | 7 XML parts, accepted score | Piano2 grand staff and rests at m.92, Koto bass clef, deleted track, tempo completeness and halfway key changes in mm.87–88 |
| 三夢記 v2 | 6 XML parts, parser snapshot with 30 regions and 494 note records | Accepted notes, repeated regions and source offsets. Crop six leading measures, relocate metadata, apply requested Piano and Harp single-treble overrides |
| 無可奈何 v3_drums | 8 XML parts, parser snapshot with 27 regions and 1,598 note records, separate automation JSON with 16 blocks | Six pitched and two percussion parts. Musical content accepted. Use the flagged passages below to improve rejected notation |
| 不繫舟 | 3 XML parts | Investigate reported drift from m.73 using a source-backed boundary comparison. The score alone cannot establish the correct onset |

All five expected scripts are present under phase_0_scripts/. The binary parser scans marker pairs and assumes Alternatives/000. Its scaled candidate timing fields disagree with the byte offsets used by band_score_v02.py. The latter rejects looped regions, groups tracks by name and combines extraction, fixed 4/4 quantization and XML generation. fix_arpeggio_tuplets.py rewrites named measures and assumes a specific number of occupied slots. notation_normalization.py adds 4/4 spelling and beaming. add_drummer.py edits parser source at runtime and appends hits using fixed file names, part IDs and a provisional kit map. These are behaviors to isolate and test individually.

The additional M01 score variants, consolidation scripts and dynamics experiment in fixtures/ are experimental evidence. The input directory contains M01 無可奈何_score.band with both root projectData and Alternatives/000/ProjectData. The other three original projects, an archive fixture and a standalone reconstructed timeline were absent at review. Source selection, field widths, velocity, region ownership, loop semantics, cached Drummer counts and automation identities remain open. No MuseScore render or fresh legacy conversion was performed during planning.

## Data contracts and migration

Use three small Python representations. A raw record carries project identity, byte offset, record type, original fields or payload, candidate links and diagnostics. A timeline event carries stable track, region instance and source-event IDs, exact ticks or rational beats, sounding pitch or raw drum number, velocity and duration where available. Metadata uses the same clock. A notation event adds written duration, chord, voice, staff, tie, tuplet, beam and direction placement. Every transformed event links back to its inputs. Log clipping, crop, snapping, collisions, exclusions and overrides. Keep the original timing intact.

Migrate one layer at a time. Compare old and new results on identical inputs before moving callers. Begin with standard-library readers and exact arithmetic. Introduce a dependency only for a specific need. Use fixture-specific expectations in tests and user overrides in config. Keep song names and bar numbers out of conversion logic.

## Implementation slices

Each row is a reviewable change with its own stopping point. P0 is discovery. P1–P3 establish the source-backed baseline. P4–P6 can be developed against small hand-verified timelines while waiting for originals, with real-project acceptance left open.

| Phase | Change and boundary | Done when |
|---|---|---|
| P0 · Freeze the baseline | Inventory and hash inputs. Record Python version, script dependencies, runnable commands, expected paths and missing inputs. Extract a semantic summary per reference covering parts, measure positions, sounding notes and directions. Capture confirmed versus inferred properties. | A second run reproduces the summaries. The audit names blocked checks, unresolved fields and comparison tolerances. Review and approve before production work. |
| P1 · Open and inspect a project | Implement safe package/ZIP member selection, ambiguity reporting and bounds-checked raw record decoding. Expose a minimal inspect command with track/region/source links, record counts, offsets and unsupported structures. | Small malformed, ambiguous and valid examples have predictable diagnostics. Against original bytes, document magic, marker pairs, record widths, endianness and track identity with sample offsets and confidence. |
| P2 · Place pitched notes | Resolve one source into region instances, then add source reuse, offsets, trimming and partial loops. Preserve overlaps. Exclude audio/vocal by default and report deleted or empty tracks distinctly. | Exact event tables pass boundary tests. Check the suspected one-byte length error and low bits against bytes. Compare repeated 三夢記 passages and 不繫舟 around m.73 when sources arrive. |
| P3 · Place metadata and crop | Decode evidenced tempo, meter and key changes. Support explicit metadata overrides. Implement explicit measure cropping first, then optional empty-leading detection using the same shift operation. | Removing six leading bars shifts every part and direction together and carries active metadata into the first bar. Fractional tempos and mid-bar changes retain exact positions. |
| P4 · Choose rhythmic values | Compare local ternary and binary grids before snapping, with configurable sixteenth default. Quantize onsets and ends separately. Preserve distinct attacks, articulations and meaningful short notes. | 無可奈何 Arpeggios mm.67–75 and 85 retain sixteenth triplets, including the partial bar. Synthetic reattacks, sustained notes and collisions have traceable outcomes and reported timing deltas. |
| P5 · Spell one voice | Convert exact rhythmic values into meter-aware durations, dots, ties, rests, beams and tuplet groups. Start with one staff and add compound-meter examples. | Every voice balances. Ties pair only fragments of one sustain. Review 無可奈何 mm.17–20 and following for excess ties and mm.81–82 for fragmentation and beams. |
| P6 · Arrange pitched parts | Form compatible chords, retain independent sustains, assign voices and staves with phrase continuity, apply clef/staff overrides and key-aware pitch spelling. Place playback tempos separately from visible marks. | Pitch and attack comparisons survive assignment. Named fixture overrides work, Piano2 m.92 loses redundant visible rests, and mid-measure keys and tempo ramps survive. |
| P7 · Export pitched scores | Serialize the notation model with exact divisions, attributes, directions, chords and voice movement. Connect the pitched pipeline to convert. | Parse output back into positions and compare with the model. Check measure lengths, backups/forwards, ties and tuplets. Open representative excerpts in MuseScore Studio and record the version and observations when available. |
| P8a · Decode Drummer attacks | Extend the shared sequence reader to recognize cached hits and distinguish generator configuration. Preserve original note numbers, velocities and provenance. | Verify or correct the reported six regions and 342 candidates against original bytes and reconcile attacks per track against both accepted percussion parts. Missing cache yields a diagnostic and requires explicit partial-output permission to skip. |
| P8b · Write percussion | Add kit mapping overrides, documented GM fallback, unknown-hit reporting, percussion voices, noteheads, display positions and instrument-aware hit durations. Support conversion and percussion-only append. | Both drum parts align with the pitched timeline. Test simultaneous hits, flams, note 33 and one-based MIDI unpitched values. Append to an existing score and compare every original part and direction before and after. |
| P9 · Release the CLI | Package inspect and convert. Finish track selection, Drummer inclusion, crop/grid and per-track/per-passage config, diagnostic and raw/timeline JSON exports. Document installation, examples, supported variants, policies and troubleshooting. | Test a clean install, both input forms, explicit partial output and deterministic repeated conversion. Record structural, timeline and human readability results separately. Mark unavailable source or visual checks pending. |

### Optional independent work

After P1, export automation payloads losslessly with offsets and candidate IDs. Compare the saved 16 blocks and reported eight non-empty blocks with the source. Decode points, units, interpolation or track ownership only with evidence. Failures in this optional path leave ordinary conversion available. Defer dynamics, hairpins, Drummer synthesis and audio transcription. Optional debug MIDI can consume the P2 timeline later.

## Baseline procedure and review

From the repository root, inventory ignored local assets as well as tracked files and parse the four reference scores with Python's standard XML reader. Record hashes before running any experiments.

```bash
rg --files --no-ignore phase_0_scripts fixtures input
find phase_0_scripts fixtures -type f -exec shasum -a 256 {} +
```

Start with PROJECT="input/M01 無可奈何_score.band". Run the legacy parser into a fresh temporary directory and compare region IDs, offsets and note tuples to its saved snapshot. For non-looped pitched baselines, run the legacy score script with a verified key override and retain its JSON sidecar. Example commands assume PROJECT and FIFTHS have been set for that fixture.

```bash
run_dir=$(mktemp -d)
python3 phase_0_scripts/band_binary_parser.py "$PROJECT" -o "$run_dir/raw.json"
python3 phase_0_scripts/band_score_v02.py "$PROJECT" -o "$run_dir/score.musicxml" --fifths "$FIFTHS"
```

For hard-coded scripts, stage copies and their expected filenames in the temporary directory. Record failures as baseline results. Compare source-backed pitches, raw ticks and identities exactly where verified. For quantized score comparisons, document tolerances per grid and passage, and account for each changed or omitted event. For visual acceptance, render the named passages at consistent scale and request musician review. Record readability decisions alongside the corresponding input, config and score revision.

## Project layout and file conventions

Place original GarageBand packages and ZIP archives in `input/` and write generated MusicXML scores to `output/`. For example, converting `input/M01 無可奈何_score.band` from the project root should default to `output/M01 無可奈何_score.musicxml`. Strip the full `.band.zip` suffix for archived projects. The planned CLI should create the output directory on demand and honor an explicit `--output` path. Both working directories are gitignored.

| Path | Purpose |
|---|---|
| `prd/` | Requirements, implementation plan and audit findings |
| `phase_0_scripts/` | Original experimental scripts for baseline comparisons |
| `fixtures/` | Local reference scores, saved parser snapshots and historical experiments |
| `input/` | Read-only source projects during conversion |
| `output/` | Generated MusicXML scores |
| `src/band2score/` | Proposed Python package. Add modules as their phases land |
| `tests/` | Proposed layer tests and end-to-end regressions. Keep small synthetic inputs under version control here |
| `pyproject.toml`, `README.md` | Planned packaging, CLI entry point, setup and usage |

Start the package with flat modules: `cli.py` for arguments and paths, `project.py` for package and ZIP selection, `decoder.py` for binary records, and `models.py` for shared data contracts. Add `timeline.py`, `rhythm.py`, `notation.py` and `musicxml.py` as those stages land. Keep cached Drummer decoding in the shared decoder and introduce `percussion.py` for kit mapping and percussion notation in P8b.
