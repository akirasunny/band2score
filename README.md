# band2score: an open-source automated notation pipeline that transforms GarageBand projects into clean, human-readable MusicXML scores

band2score is an open-source local Python CLI that converts GarageBand projects into editable MusicXML scores for MuseScore Studio. It supports end-to-end conversion of MIDI instrument tracks and cached Drummer performances from a `.band` package or `.band.zip` archive. The next step is dynamics analysis and support for writing musical dynamics into the score.

## Convert a project

```sh
band2score convert "input/<.band-file-name>.band"
```

Replace `<.band-file-name>` with the project name without its extension. Conversion includes MIDI instrument tracks and cached Drummer performances by default. Projects without Drummer tracks export normally. Use `--pitched-only` to exclude Drummer tracks. The explicit `--include-drums` flag has the same effect as the default. By default, the converter creates `output/` and writes `output/<.band-file-name>.musicxml`. Choose a fresh filename with `--output` for subsequent exports.

## Installation

From the repository root, use Python 3.11 or newer to install the CLI in a virtual environment.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
band2score convert --help
```

To run the test suite in the same shell, use `python -m unittest discover -s tests -v`.

## Conversion options

```sh
band2score convert "input/<.band-file-name>.band.zip"
band2score convert "input/<.band-file-name>.band" --pitched-only --output "output/pitched-score.musicxml"
```

Conversion accepts the same quantization, crop, metadata and staff options as the arranged view. The exporter reports written timing adjustments with the original ticks and source occurrence. MusicXML attack and release offsets preserve the encoded playback times.

### Choose a staff layout

band2score infers each pitched track’s staff layout from its notes. GarageBand’s saved Score Editor layout is not currently imported. Automatic layout selects a grand staff when the track spans both sides of middle C and a simultaneous chord spans more than an octave. Otherwise the median pitch determines bass or treble clef. A piano line that moves between low and high registers can therefore receive a single clef.

To choose the layout yourself, put the track name from the arranged view in a JSON file, for example `{"<track-name>":"grand"}`. The supported values are `treble`, `bass`, and `grand`.

```sh
band2score convert "input/<.band-file-name>.band" --staff-overrides "<staff-file-name>.json"
```

## Append Drummer parts

```sh
band2score append-drums "input/<.band-file-name>.band" "output/pitched-score.musicxml" --output "output/score-with-drums.musicxml"
```

Use the same crop and meter settings when appending. The base score must be uncompressed score-partwise MusicXML with matching measure numbers, meter and duration in every part. New exports carry a project hash and crop tick for an additional alignment check. For older files without those markers, ensure the files represent the same passage. Both commands write to a fresh destination. Drummer tracks lacking a usable cache produce an error; `--omit-unavailable-drums` explicitly permits skipping the affected tracks.

Use `--kit-map "<kit-file-name>.json"` to customize a track's display mapping. For example, `{"Drummer":{"33":{"name":"Custom hit","step":"F","octave":4,"notehead":"x"}}}` keeps MIDI note 33 and changes its printed mapping. Unmapped instruments retain their raw number and receive a diagnostic. Same-note hits that share a written position report the original source offsets. The timeline retains each original velocity and timing. Details are recorded locally in `prd/phases/phase-8b-percussion.md`.

## Inspect a project

```sh
band2score inspect "input/<.band-file-name>.band" --output "output/inspection.json"
```

Inspection writes JSON to stdout by default. The report includes source signatures, records, raw automation and diagnostics.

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

The arranged view groups compatible pitches into chords, assigns independent voices, and spells each attack using its active key. Use `--measure` to select bars. Pass `--staff-overrides "<staff-file-name>.json"` with a JSON object such as `{"<track-name>":"grand"}`, using track names present in your project. Each voice has an exact clock; auxiliary rests carry a visibility flag. Inspect `arrangement_diagnostics` for off-grid intervals. Phase reports live locally under `prd/phases/`.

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

Key overrides can use `measure` in place of `tick`. Measure numbers are one-based on the original timeline before cropping. Use one decimal place: `"87.0"` is the start of measure 87, and `"87.5"` is halfway through it (beat 3 in 4/4). The effective meter, including any tick-based meter overrides, determines the length of that bar. Each key stays in effect until the next entry.

```sh
band2score convert "input/<.band-file-name>.band" --metadata-overrides "<metadata-file-name>.json" --output "output/<.band-file-name>-keys.musicxml"
```

Tempo entries accept fractional input and report the nearest whole BPM. For example, 67.1649 becomes 67 and 68.5 becomes 69. The timeline retains the source of every effective metadata event. Local phase notes: `prd/phases/phase-3-metadata.md`.

The implementation plan includes a baseline command for the experimental parser. The legacy scripts, fixtures, source projects, and generated outputs are gitignored local assets. [Baseline procedure](prd/implementation-plan.md#baseline-procedure-and-review)

CLI argument and processing errors print a path to a timestamped JSON report in `logs/` under the current working directory. For unresolved pitched regions, the report includes track names, playback flags, source byte offsets and candidate timing fields.

## Repository layout

| Path | Contents |
|---|---|
| `src/band2score/` | CLI, GarageBand parser, timeline reconstruction, notation and MusicXML export |
| `examples/` | Sample configuration files |
| `tests/` | Unit tests and end-to-end conversion regressions |
| `prd/` | Product requirements and implementation plan |
| `pyproject.toml` | Python package metadata and CLI entry point |

## Acceptance

A conversion passes when the exported score opens in MuseScore Studio, represents the intended performance across all included parts, and is readable and editable by a musician. Repeated conversions with the same input and settings must produce identical scores. Any omissions or adjustments must be traceable to the source. [MVP requirements](<prd/GarageBand to MusicXML Converter — MVP v2.md>) · [Phased implementation plan](prd/implementation-plan.md)
