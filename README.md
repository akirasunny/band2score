# band2score: transform GarageBand projects into clean, human-readable MusicXML scores

band2score is a local-first Python project for turning GarageBand instrumental tracks into readable, editable MusicXML scores for MuseScore Studio. Its first goal is to preserve the performance across all parts while making sustained notes, repeated attacks, tuplets, and rests easy to read.

**Status:** The CLI inspects raw projects and reconstructs pitched-note timelines for Python 3.11+. Score conversion is planned.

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

Place a GarageBand package (`.band`) or zipped package (`.band.zip`) in `input/`. The planned converter reads the source in place and writes a score with the same base name under `output/`. For example, both `input/My Song.band` and `input/My Song.band.zip` map to `output/My Song.musicxml`. Use `--output` to choose a different destination.

```sh
mkdir -p output
band2score inspect "input/My Song.band" --output "output/inspection.json"
# Planned conversion command
# band2score convert "input/My Song.band.zip"
```

Inspection writes JSON to stdout by default. With `--output`, choose a new file outside the source package. The report includes source signatures, offsets, candidate track associations, pitched notes, raw automation and diagnostics. [Inspection format and evidence](prd/phase-1-format-notes.md)

## Inspect a pitched timeline

```sh
mkdir -p output
band2score inspect "input/M01 無可奈何_score.band" --timeline --output "output/timeline.json"
```

The timeline records each pitched event's project onset and exclusive end in integer ticks. It retains the raw source tick, duration, candidate velocity, region and note offsets. The diagnostics identify clipped events, omitted notes and regions with unresolved playback fields. The same command accepts a ZIP. [Timing convention, support and baseline](prd/phase-2-timeline.md)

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

Compare pitches, attacks, durations, and metadata against verified project evidence. Check representative passages in MuseScore Studio for readability, including the Arpeggios triplets in 無可奈何 and the Piano2 rests in 名二子說. The brief identifies which musical properties the user has accepted and which passages still need correction. [MVP requirements](<prd/GarageBand to MusicXML Converter — MVP v2.md>) · [Phased implementation plan](prd/implementation-plan.md)
