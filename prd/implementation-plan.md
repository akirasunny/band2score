# band2score implementation plan

## Scope and starting evidence

Ship a local, deterministic Python 3.11+ CLI that inspects a GarageBand package or ZIP and produces editable multi-part MusicXML. Preserve accepted attacks, pitches and timeline placement while improving what a player reads on the page. Keep the legacy scripts and references read-only.

Use source packages, parser snapshots and accepted scores to establish a baseline. Record which properties a musician has verified, which come from byte-level inspection and which require more evidence. Keep fixture inventories, counts and passage-specific observations in the local phase reports.

Compare legacy and current decoding of region boundaries, source offsets and cached events. Legacy scripts may assume a fixed meter, hard-code track names or repair individual passages after serialization. Preserve their reproducible musical results while testing those assumptions independently.

## Data contracts and migration

Use three small Python representations. A raw record carries project identity, byte offset, record type, original fields or payload, candidate links and diagnostics. A timeline event carries stable track, region instance and source-event IDs, exact ticks or rational beats, sounding pitch or raw drum number, velocity and duration where available. Metadata uses the same clock. A notation event adds written duration, chord, voice, staff, tie, tuplet, beam and direction placement. Every transformed event links back to its inputs. Log clipping, crop, snapping, collisions, exclusions and overrides. Keep the original timing intact.

Migrate one layer at a time. Compare old and new results on identical inputs before moving callers. Begin with standard-library readers and exact arithmetic. Introduce a dependency only for a specific need. Use fixture-specific expectations in tests and user overrides in config. Keep song names and bar numbers out of conversion logic.

## Implementation slices

Each row is a reviewable change with its own stopping point. P0 is discovery. P1–P3 establish the source-backed baseline. P4–P6 can be developed against small hand-verified timelines while waiting for originals, with real-project acceptance left open.

| Phase | Change and boundary | Done when |
|---|---|---|
| P0 · Freeze the baseline | Inventory and hash inputs. Record Python version, script dependencies, runnable commands, expected paths and missing inputs. Extract a semantic summary per reference covering parts, measure positions, sounding notes and directions. Capture confirmed versus inferred properties. | A second run reproduces the summaries. The audit names blocked checks, unresolved fields and comparison tolerances. Review and approve before production work. |
| P1 · Open and inspect a project | Implement safe package/ZIP member selection, ambiguity reporting and bounds-checked raw record decoding. Expose a minimal inspect command with track/region/source links, record counts, offsets and unsupported structures. | Small malformed, ambiguous and valid examples have predictable diagnostics. Against original bytes, document magic, marker pairs, record widths, endianness and track identity with sample offsets and confidence. |
| P2 · Place pitched notes | Resolve one source into region instances, then add source reuse, offsets, trimming and partial loops. Preserve overlaps. Exclude audio/vocal by default and report deleted or empty tracks distinctly. | Exact event tables pass boundary tests. Check the suspected one-byte length error and low bits against bytes. Compare source-backed passages across repeated, trimmed and partial-loop boundaries. |
| P3 · Place metadata and crop | Decode evidenced tempo, meter and key changes. Support explicit metadata overrides. Implement explicit measure cropping first, then optional empty-leading detection using the same shift operation. | Removing six leading bars shifts every part and direction together and carries active metadata into the first bar. Fractional tempos and mid-bar changes retain exact positions. |
| P4 · Choose rhythmic values | Compare local ternary and binary grids before snapping, with configurable sixteenth default. Quantize onsets and ends separately. Preserve distinct attacks, articulations and meaningful short notes. | Complete and partially occupied arpeggio passages retain sixteenth triplets, including the partial bar. Synthetic reattacks, sustained notes and collisions have traceable outcomes and reported timing deltas. |
| P5 · Spell one voice | Convert exact rhythmic values into meter-aware durations, dots, ties, rests, beams and tuplet groups. Start with one staff and add compound-meter examples. | Every voice balances. Ties pair only fragments of one sustain. Review sustained and syncopated passages for excess ties, fragmented durations and beam grouping. |
| P6 · Arrange pitched parts | Form compatible chords, retain independent sustains, assign voices and staves with phrase continuity, apply clef/staff overrides and key-aware pitch spelling. Place playback tempos separately from visible marks. | Pitch and attack comparisons survive assignment. Track overrides work, parallel voices retain only necessary visible rests, and mid-measure keys and tempo ramps survive. |
| P7 · Export pitched scores | Serialize the notation model with exact divisions, attributes, directions, chords and voice movement. Connect the pitched pipeline to convert. | Parse output back into positions and compare with the model. Check measure lengths, backups/forwards, ties and tuplets. Open representative excerpts in MuseScore Studio and record the version and observations when available. |
| P8a · Decode Drummer attacks | Extend the shared sequence reader to recognize cached hits and distinguish generator configuration. Preserve original note numbers, velocities and provenance. | Verify or correct the candidate hit counts against original bytes and reconcile attacks per track against the accepted percussion parts. Missing cache yields a diagnostic and requires explicit partial-output permission to skip. |
| P8b · Write percussion | Add kit mapping overrides, documented GM fallback, unknown-hit reporting, percussion voices, noteheads, display positions and instrument-aware hit durations. Support conversion and percussion-only append. | Both drum parts align with the pitched timeline. Test simultaneous hits, flams, note 33 and one-based MIDI unpitched values. Append to an existing score and compare every original part and direction before and after. |
| P9 · Release the CLI | Package inspect and convert. Finish track selection, Drummer inclusion, crop/grid and per-track/per-passage config, diagnostic and raw/timeline JSON exports. Document installation, examples, supported variants, policies and troubleshooting. | Test a clean install, both input forms, explicit partial output and deterministic repeated conversion. Record structural, timeline and human readability results separately. Mark unavailable source or visual checks pending. |

### Optional independent work

After P1, export automation payloads losslessly with offsets and candidate IDs. Compare saved block boundaries and payloads with the source. Decode points, units, interpolation or track ownership only with evidence. Failures in this optional path leave ordinary conversion available. The next development step is dynamics analysis and support, using verified automation data. Drummer synthesis and audio transcription remain outside scope. Optional debug MIDI can consume the P2 timeline later.

## Baseline procedure and review

From the repository root, inventory ignored local assets as well as tracked files and parse the reference scores with Python's standard XML reader. Record hashes before running any experiments.

```bash
rg --files --no-ignore phase_0_scripts fixtures input
find phase_0_scripts fixtures -type f -exec shasum -a 256 {} +
```

Set `PROJECT` to the source package path. Run the legacy parser into a fresh temporary directory and compare region IDs, offsets and note tuples to its saved snapshot. For non-looped pitched baselines, run the legacy score script with a verified key override and retain its JSON sidecar. Example commands assume PROJECT and FIFTHS have been set for that fixture.

```bash
run_dir=$(mktemp -d)
python3 phase_0_scripts/band_binary_parser.py "$PROJECT" -o "$run_dir/raw.json"
python3 phase_0_scripts/band_score_v02.py "$PROJECT" -o "$run_dir/score.musicxml" --fifths "$FIFTHS"
```

For hard-coded scripts, stage copies and their expected filenames in the temporary directory. Record failures as baseline results. Compare source-backed pitches, raw ticks and identities exactly where verified. For quantized score comparisons, document tolerances per grid and passage, and account for each changed or omitted event. For visual acceptance, render the named passages at consistent scale and request musician review. Record readability decisions alongside the corresponding input, config and score revision.

## Project layout and file conventions

Place original GarageBand packages and ZIP archives in `input/` and write generated MusicXML scores to `output/`. For example, converting `input/<.band-file-name>.band` from the project root should default to `output/<.band-file-name>.musicxml`. Strip the full `.band.zip` suffix for archived projects. The CLI creates the output directory on demand and honors an explicit `--output` path. Both working directories are gitignored.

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

Use packages under `src/band2score/`. Project selection and raw decoding belong in `parser/`, region playback in `timeline/`, rhythmic and notation decisions in `normalization/`, and serialization and percussion append in `musicxml/`. Add the optional `midi/` exporter when scheduled. See the local Phase 0 audit in `prd/phases/phase-0-audit.md` for the reproduced baseline and Phase 1 handoff.
