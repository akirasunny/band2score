# band2score: transform GarageBand projects into clean, human-readable MusicXML scores

band2score is a local-first Python project for turning GarageBand instrumental tracks into readable, editable MusicXML scores for MuseScore Studio. Its first goal is to preserve the performance across all parts while making sustained notes, repeated attacks, tuplets, and rests easy to read.

**Status:** The CLI runs on Python 3.11+ and inspects raw projects, reconstructs pitched-note timelines, applies metadata overrides and measure crops, normalizes pitched rhythms, and exports editable MusicXML with pitched and cached Drummer parts.

## Installation

From the repository root, use Python 3.11 or newer to install the CLI in a virtual environment.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
band2score inspect --help
```

To run the test suite in the same shell, use `python -m unittest discover -s tests -v`.

## Working with project files

In CLI examples, replace `<.band-file-name>` with the project name without its extension. Place a GarageBand package (`.band`) or zipped package (`.band.zip`) in `input/`. The converter reads the source in place and writes a score with the same base name under `output/`. For example, both `input/<.band-file-name>.band` and `input/<.band-file-name>.band.zip` map to `output/<.band-file-name>.musicxml`. Use `--output` to choose a different destination.

```sh
mkdir -p output
band2score inspect "input/<.band-file-name>.band" --output "output/inspection.json"
band2score convert "input/<.band-file-name>.band.zip"
```

Inspection writes JSON to stdout by default. With `--output`, choose a new file outside the source package. The report includes source signatures, offsets, candidate track associations, pitched notes, raw automation and diagnostics. Local phase notes: `prd/phases/phase-1-format-notes.md`.

## Export a pitched score

```sh
band2score convert "input/<.band-file-name>.band" --pitched-only
```

For a project containing Drummer tracks, `--pitched-only` confirms their exclusion and the CLI lists their names. For a pitched project this flag is optional. The converter creates the output directory and requires a new destination filename. Use `--output` for another location. Conversion accepts the same quantization, measure-crop, metadata override and staff override options as the arranged view.

The exporter reports any written timing adjustments on stderr with the original ticks and source occurrence. MusicXML attack and release offsets preserve the encoded playback times. Individual notation applications can interpret these offsets differently. See the local report in `prd/phases/phase-7-musicxml.md`.

## Export Drummer parts

```sh
band2score convert "input/<.band-file-name>.band" --include-drums --output "output/full-score.musicxml"
band2score append-drums "input/<.band-file-name>.band" "output/pitched-score.musicxml" --output "output/score-with-drums.musicxml"
```

Use the same crop and meter settings when appending. The base score must be uncompressed score-partwise MusicXML with matching measure numbers, meter and duration in every part. New exports carry a project hash and crop tick for an additional alignment check. For older files without those markers, ensure the files represent the same passage. Both commands write to a fresh destination. Drummer tracks lacking a usable cache produce an error; `--omit-unavailable-drums` explicitly permits skipping the affected tracks.

Use `--kit-map "<kit-file-name>.json"` to customize a track's display mapping. For example, `{"Drummer":{"33":{"name":"Custom hit","step":"F","octave":4,"notehead":"x"}}}` keeps MIDI note 33 and changes its printed mapping. Unmapped instruments retain their raw number and receive a diagnostic. Same-note hits that share a written position report the original source offsets. The timeline retains each original velocity and timing. Details are recorded locally in `prd/phases/phase-8b-percussion.md`.

## Inspect a musical timeline

```sh
mkdir -p output
band2score inspect "input/<.band-file-name>.band" --timeline --output "output/timeline.json"
```

The timeline records each pitched event's project onset and exclusive end in integer ticks. It retains the raw source tick, duration, candidate velocity, region and note offsets. The diagnostics identify clipped events, omitted notes and regions with unresolved playback fields. The same command accepts a ZIP. Local phase notes: `prd/phases/phase-2-timeline.md`.

For recognized Drummer regions, raw inspection includes `cached_hits`. Timeline JSON includes a separate `percussion` object with raw MIDI numbers, candidate velocities, source byte offsets, and project attack ticks. Its diagnostics identify excluded attacks, small early-attack adjustments and regions without a usable cache. Explicit measure cropping shifts pitched and percussion events together.

## Inspect normalized rhythms

```sh
mkdir -p output
band2score inspect "input/<.band-file-name>.band" --normalized --quantize 1/16 --output "output/rhythm.json"
```

The default binary grid is a sixteenth note. Choose `1/8`, `1/16`, or `1/32` with `--quantize`. The normalizer detects local triplets before snapping and reports their group and slot. Each event includes original and adjusted timing; check `rhythm_diagnostics` for collisions, omitted clipped fragments, and timing preserved off the grid. Cropping and metadata overrides also work with `--normalized`. Local phase notes: `prd/phases/phase-4-rhythm.md`.

## Review written measures

```sh
mkdir -p output
band2score inspect "input/<.band-file-name>.band" --notation --measure 81 --measure 82 --output "output/notation.json"
```

Omit `--measure` for the full project. Measure numbers start at 1 on the current timeline, including after a crop. Each track contains written notes, rests, tie endpoints, beam levels and tuplet groups. Check `notation_diagnostics` for overlapping notes awaiting voice assignment and intervals that could not be spelled exactly. The measure filter selects the displayed bars; diagnostics cover the full project. Local phase notes: `prd/phases/phase-5-notation.md`.

## Review an arranged part

```sh
band2score inspect "input/<.band-file-name>.band" --arranged --output "output/arrangement.json"
```

The arranged view groups compatible pitches into chords, assigns independent voices, and spells each attack using its active key. Use `--measure` to select bars. Pass `--staff-overrides "<staff-file-name>.json"` with a JSON object such as `{"Piano2":"grand","Koto":"bass","Harp":"treble"}`, using track names present in your project. Each voice has an exact clock; auxiliary rests carry a visibility flag. Inspect `arrangement_diagnostics` for off-grid intervals. Phase reports live locally under `prd/phases/`.

## Crop a timeline and override metadata

To remove the first six original measures, start at measure 7. Measure numbers are one-based. The meter map determines the cut tick across meter changes.

```sh
band2score inspect "input/<.band-file-name>.band" --timeline --start-measure 7 --output "output/cropped.json"
```

Use `--trim-empty-leading` for automatic cropping. It preserves the first occupied measure and reports an error if unresolved tracks could contain an earlier attack. Use an explicit start measure in that case.

Pass `--metadata-overrides "<metadata-file-name>.json"` with `--timeline` to set tempo, meter or key at original project ticks. Each entry takes precedence over the same kind of source event at that tick. For example, this file supplies an opening meter and a mid-measure key change.

```json
[
  {"kind": "meter", "tick": 0, "beats": 4, "beat_type": 4},
  {"kind": "key", "tick": 1920, "tonic": "D", "mode": "minor"}
]
```

Key overrides can use `measure` in place of `tick`. Measure numbers are one-based on the original timeline before cropping. Use one decimal place: `"87.0"` is the start of measure 87, and `"87.5"` is halfway through it (beat 3 in 4/4). The effective meter, including any tick-based meter overrides, determines the length of that bar. Each key stays in effect until the next entry. [M12 five-key configuration](examples/m12-key-signatures.json)

```sh
band2score convert "input/<.band-file-name>.band" --metadata-overrides examples/m12-key-signatures.json --output "output/<.band-file-name>-keys.musicxml"
```

Tempo entries accept fractional input and report the nearest whole BPM. For example, 67.1649 becomes 67 and 68.5 becomes 69. The timeline retains the source of every effective metadata event. Local phase notes: `prd/phases/phase-3-metadata.md`.

The implementation plan includes a baseline command for the experimental parser. The legacy scripts, fixtures, source projects, and generated outputs are gitignored local assets. [Baseline procedure](prd/implementation-plan.md#baseline-procedure-and-review)

## MVP scope

- Reconstruct instrument tracks from regions, including trims, source offsets, and loops. Keep tempo, meter, and key changes aligned when cropping leading measures.
- Preserve distinct attacks and sustained notes. Use local rhythmic context for tuplets, then spell ties, beams, rests, chords, voices, and staves. Allow track selection and staff or clef overrides.
- Add percussion parts from cached GarageBand Drummer events where verified. Preserve original MIDI note numbers and velocities and report uncertain kit mappings. Audio transcription and Drummer pattern synthesis are outside the MVP.
- Keep raw records and event provenance available for diagnostics. Optional automation inspection exports data separately. Dynamics engraving is deferred.

## Repository layout

| Directory | Purpose |
|---|---|
| `input/`, `output/` | Local source projects and generated scores, respectively |
| `phase_0_scripts/` | Experimental parser, score generator, and notation patches used to establish the baseline |
| `fixtures/` | Reference scores, saved parser snapshots, and historical experiments |
| `prd/` | Requirements and implementation plan |
| `src/band2score/` | Python package, organized by processing stage |
| `tests/` | Layer tests, synthetic cases, and local-project regressions |

The target package layout grows as each stage is implemented.

```text
src/band2score/
├── cli.py                 # Commands, paths, and configuration
├── parser/                # Read project files and decode raw records
├── timeline/              # Resolve region playback and place metadata
├── normalization/
│   ├── rhythm.py          # Quantize timing and identify tuplets
│   └── notation.py        # Assign voices and staves and spell written rhythms
├── musicxml/              # Serialize notation and append percussion parts
└── midi/                  # Optional export of the reconstructed performance
```

Both exporters share the timeline. MusicXML consumes the notation model after normalization. MIDI can read the timeline directly to retain performance timing for debugging.

## Acceptance

Compare pitches, attacks, durations, and metadata against verified project evidence. In MuseScore Studio, check that triplet groupings are clear and that parallel voices display only the rests a player needs to read. The brief identifies which musical properties the user has accepted and which passages still need correction. [MVP requirements](<prd/GarageBand to MusicXML Converter — MVP v2.md>) · [Phased implementation plan](prd/implementation-plan.md)
