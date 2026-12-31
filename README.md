# band2score: an open-source automated notation pipeline that transforms GarageBand projects into clean, human-readable MusicXML scores

<p align="center">
  <img src="frontend/app/icon.svg" width="60" height="60" alt="">
  <img src="docs/assets/wordmark.svg" width="258" height="60" alt="band2score">
</p>

Convert GarageBand projects into editable MusicXML scores for MuseScore Studio using the macOS GUI or the Python CLI. Both run locally and support MIDI instrument tracks and cached Drummer performances from `.band` packages and `.band.zip` archives. Verified track-volume automation becomes editable dynamics and crescendo or diminuendo hairpins.

**[Download band2score for Intel Macs](dist/macos/band2score-macOS-x86_64.zip?raw=true)** · ZIP, 16 MB · Tested with Chrome · [First-launch instructions](#launch-from-finder)

## Local GUI for macOS

<p align="center">
  <img src="docs/assets/band2score-gui.png" width="540" alt="band2score on macOS showing the project drop area, output destination, starting measure, Drummer and dynamics options, and Convert to MusicXML button">
</p>

### Launch from Finder

Unzip the [macOS download](dist/macos/band2score-macOS-x86_64.zip?raw=true) or use the archive you built in `dist/macos/`. Move **band2score.app** to **Applications** and double-click it. The app includes Python, the conversion worker and the built interface. Choose **Quit** in the browser tab to stop the app.

The current build was tested on **Intel Macs with Chrome**. Safari and native Apple Silicon builds still need verification.

#### If macOS blocks the first launch

This build is ad-hoc signed and has not been notarized by Apple. Gatekeeper may say it cannot verify the developer or check the app for malicious software. Proceed only if you trust the download source and are confident the app hasn't been altered.

1. Try to open **band2score.app** in Finder, then dismiss the warning.
2. Open **Apple menu → System Settings → Privacy & Security** and scroll to **Security**.
3. Find the message about **band2score** and click **Open Anyway**. Authenticate if prompted, then confirm **Open**.

macOS remembers the exception for this app. Leave Gatekeeper enabled. **If macOS says the app is damaged or will harm your Mac, stop.** See [Apple’s guide to safely opening Mac apps](https://support.apple.com/en-us/102445).

## GarageBand version recommendation

We recommend GarageBand 10.4.14 or later.

### Run from a checkout

The [local interface](prd/gui-implementation-plan.md) converts one project at a time. From the repository root, [create and activate a Python virtual environment](#install-the-cli-and-convert-a-project) and build the frontend once with Node.js 24 and npm.

```sh
python3 -m pip install -e '.[gui]'
npm --prefix frontend ci
npm --prefix frontend run build
band2score-gui
```

### Conversion and troubleshooting

The launcher opens a private session in your browser. The server listens on a temporary port on `127.0.0.1`. Projects, settings, exports and reports stay on your Mac. If the tab fails to open, run `band2score-gui --no-browser` from the checkout or `/Applications/band2score.app/Contents/MacOS/band2score --no-browser` from Terminal and copy the full URL, including the fragment. Keep it private. If a session has expired, launch again and use the new URL.

Choose **Browse…** or drop a `.band` package or `.band.zip` archive. Drops create a temporary local copy. Use Browse for projects over 2,048 files, requests over 512 MiB or browsers that cannot read package directories. Check the proposed path under `~/Music/band2score/` and use **Change…** to select a fresh destination. Existing files are never overwritten.

**Start at** keeps the beginning by default. Choose **First occupied measure** to trim empty bars or **Specific measure** to enter an original measure number starting at 1. Drummer tracks and dynamics are enabled by default. **Advanced settings** lets you change the pitched rhythm grid or explicitly skip entire Drummer tracks with unavailable caches.

Under **Advanced settings → JSON overrides**, expand **Tempo, meter and key**, **Staff layouts** or **Drummer kit map**. Type JSON directly or use **Choose…** to import a UTF-8 file. **Show example** displays a sample without changing the editor. Use track names from your project. **Reset** clears that override. Blank editors, empty metadata arrays and empty mappings have no effect. Turning off Drummer tracks also disables the kit map.

Conversion uses the visible text, including edits made after import. The app leaves the original files untouched and removes temporary JSON files when the worker exits. The complete conversion settings request can be up to 1 MiB. Changing projects clears all overrides.

If the destination exists, confirm the suggested numbered filename or choose a new path, then convert again. After export, use **Reveal in Finder** and expand **Conversion details** to review any warnings. If conversion fails, **Show report** displays the CLI report when available. Adjust settings and retry without reselecting the project.

Use **Quit** or press Ctrl-C in the launching terminal to stop the server and remove staged files. Closing the tab alone leaves the server running. CLI error reports for GUI jobs are under `~/Library/Application Support/band2score/logs/`.

For GUI tests, install `python -m pip install -e '.[gui,gui-test]'` and run `python -m unittest discover -s tests -v`. Rebuild after frontend edits. Run `npm --prefix frontend test`, `npm --prefix frontend run typecheck` and `npm --prefix frontend run lint` to check the TypeScript sources.

### Build and verify the macOS archive

With the virtual environment active on macOS, install the Xcode command line tools and Node.js 24, then run these commands from the repository root.

```sh
python -m pip install -e '.[gui,macos-build]'
npm --prefix frontend ci
python scripts/build_macos.py
python scripts/verify_macos.py
```

The build regenerates the static frontend, creates the Finder icon and app, verifies its signature and replaces the ZIP for the build architecture in `dist/macos/`. The verifier defaults to local projects in `input/`. Use `--input-dir` for another project directory or `--archive` to test a downloaded ZIP without replacing the tracked file. It extracts the archive into a temporary folder, checks its signature, architecture and version, then compares two packaged conversions per input with the CLI. It expects `empty.band` and `empty_w_vocal.band` to fail with no pitched parts. Source hashes and symlink targets are checked again at the end. See the [GUI release checks](prd/gui-implementation-plan.md#4-verify-and-distribute-the-first-release) for fixture coverage.

Maintainers can also [build and review Intel and Apple Silicon candidates](prd/ci-cd-implementation-plan.md#request-a-build) with GitHub Actions. The [release workflow](prd/ci-cd-implementation-plan.md#rehearse-a-release) defaults to a dry run and requires explicit approval to publish.

## How conversion works

```mermaid
flowchart TD
    package["GarageBand .band package"] --> read
    archive["ZIP containing a GarageBand project"] --> read
    read["Select ProjectData and decode regions, notes, automation and metadata"] --> timeline
    timeline["Place events on the project timeline<br/>--metadata-overrides · --start-measure or --trim-empty-leading"] --> rhythm
    timeline --> drums
    rhythm["Quantize pitched rhythms and arrange voices and staves<br/>--quantize · --staff-overrides"] --> write
    drums["Prepare cached Drummer parts by default<br/>--pitched-only skips this branch<br/>--kit-map customizes percussion notation"] --> write
    write["Write editable MusicXML with dynamics and hairpins<br/>--dynamics=False omits both"] --> score["output/project.musicxml or a fresh --output path"]
    read -.-> failure
    timeline -.-> failure
    drums -.-> failure
    rhythm -.-> failure
    write -.-> failure
    failure["Blocking error at any stage"] --> report["Exit with an error and print the JSON report path in logs/"]
    report --> retry["Check the failing stage, adjust the input or flags, then retry"]
```

Timing adjustments and percussion diagnostics appear on stderr. When conversion stops, the error report identifies the failing stage. Use `band2score inspect project.band --timeline` to examine note placement and crop decisions. If unresolved playback prevents automatic trimming, supply a known `--start-measure`. If a Drummer track lacks a usable cache, `--omit-unavailable-drums` lets conversion skip that track. If the output already exists, choose a fresh `--output` path.

## Install the CLI and convert a project

From the repository root, use Python 3.11 or newer to install the CLI in a virtual environment.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
```

Convert a GarageBand project by passing its path to `band2score convert`.

```sh
band2score convert "input/My Song.band"
```

Replace `input/My Song.band` with your project path. This example creates `output/` if needed and writes `output/My Song.musicxml`. Choose a fresh filename with `--output` for subsequent exports.

Conversion includes MIDI instrument tracks and cached Drummer performances by default. Projects without Drummer tracks export normally. Use `--pitched-only` to exclude Drummer tracks. The explicit `--include-drums` flag has the same effect as the default.

Run `band2score convert --help` for all options. To run the test suite in the same shell, use `python -m unittest discover -s tests -v`.

## Repository layout

| Path | Contents |
|---|---|
| `src/band2score/` | CLI, GarageBand parser, timeline reconstruction, notation and MusicXML export |
| `frontend/` | Next.js and TypeScript interface served by `src/band2score/gui/` |
| `examples/` | Sample configuration files |
| `tests/` | Unit tests and end-to-end conversion regressions |
| `prd/` | Product requirements and implementation plan |
| `pyproject.toml` | Python package metadata and CLI entry point |

## Conversion options

```sh
band2score convert "input/<.band-file-name>.band.zip"
band2score convert "input/<.band-file-name>.band" --pitched-only --output "output/pitched-score.musicxml"
```

Dynamics and hairpins are enabled by default. Pass `--dynamics=False` to omit both from a MusicXML export, for example:

```sh
band2score convert "input/<.band-file-name>.band" --dynamics=False --output "output/score-without-dynamics.musicxml"
```

Conversion accepts the same quantization, crop, metadata and staff options as the arranged view. The exporter reports written timing adjustments with the original ticks and source occurrence. MusicXML attack and release offsets preserve the encoded playback times.

### Empty configuration files

Omit an override option to use the defaults. For a configuration file with no overrides, use `[]` for `--metadata-overrides` and `{}` for `--staff-overrides` or `--kit-map`. These rules apply wherever each option is supported, including inspection and percussion append.

All three options reject blank files and top-level JSON `null`. Earlier versions silently accepted `null` for metadata and staff overrides. Replace it with the corresponding empty array or object, or omit the option.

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

On `append-drums`, `--dynamics=False` omits dynamics from the new percussion parts and preserves all markings in the base score. Use the same crop and meter settings when appending. The base score must be uncompressed score-partwise MusicXML with matching measure numbers, meter and duration in every part. New exports carry a project hash and crop tick for an additional alignment check. For older files without those markers, ensure the files represent the same passage. Both commands write to a fresh destination. Drummer tracks lacking a usable cache produce an error; `--omit-unavailable-drums` explicitly permits skipping the affected tracks.

Use `--kit-map "<kit-file-name>.json"` to customize a track's display mapping. For example, `{"Drummer":{"33":{"name":"Custom hit","step":"F","octave":4,"notehead":"x"}}}` keeps MIDI note 33 and changes its printed mapping. Unmapped instruments retain their raw number and receive a diagnostic. Same-note hits that share a written position report the original source offsets. The timeline retains each original velocity and timing. Details are recorded locally in `prd/phases/phase-8b-percussion.md`.

## Inspect a project

```sh
band2score inspect "input/<.band-file-name>.band" --output "output/inspection.json"
```

Inspection writes JSON to stdout by default. The report includes source signatures, records, raw automation and diagnostics.

### Inspect volume automation

In the default inspection JSON, select `records[]` with `kind == "automation"`. Each block retains its region and sequence IDs, payload offset, length and hex. Its `automation.cells` array follows file order. Recognized volume points expose the source offset, raw integer time and value, candidate project tick, normalized value, variant, parameter and flags. The enclosing report identifies the exact ProjectData by SHA-256. A unique instrument environment match supplies `track_id` and `track_name`; `instrument_region_offsets` links the block to pitched or Drummer records by full owner ID. The same track can own multiple blocks. Check `automation.diagnostics` for malformed framing, unsupported cells or unresolved ownership before using a block.

The supported layout uses 16-byte cells starting at sequence +36. In the dynamics reference snapshot, cell fields appear four bytes later within a window starting at sequence +32, and the snapshot’s `sequence_id` matches the inspector’s `region_id`. To reconcile files from different saves, match those IDs and payload bytes before comparing absolute offsets.

| Bytes in a +36 cell | Observed interpretation |
|---|---|
| 0–1 | Volume points begin with B0 and variant 00 or 20 (hex). Both variants occur along the same visible volume curve. |
| 2–7 | Unsigned little-endian time divided by 65,536, minus the candidate project origin (38,400 ticks on the supported clock). |
| 8–11 | Unsigned little-endian value divided by 2²⁴. Other local projects contain fractional values above 127, up to 128 − 2⁻²⁴. Inspection retains that precision. |
| 12–15 | The observed volume family has bytes 07 00 00 and final flags 00, 01, 40 or 41 (hex). Exact flag meanings remain open. |

GarageBand’s saved `WindowImage.jpg` in the dynamics reference project labels the Flute and Strings curves “Volume.” Using 960 ticks per quarter in 4/4, Flute reaches the floor just before bar 17 (decoded bar 16.75), and Strings dips and recovers around bar 42. The Flute opening point at file offset 731051 belongs to owner 124, region 32, sequence 158. It decodes to tick zero and value 34.217. These visual anchors corroborate ownership, timing and relative level. Absolute fader calibration and interpolation remain open. The observed parameter value also agrees with the MIDI controller assignment for channel volume. [MIDI Association controller table](https://midi.org/midi-1-0-control-change-messages)

## Inspect a musical timeline

```sh
mkdir -p output
band2score inspect "input/<.band-file-name>.band" --timeline --output "output/timeline.json"
```

The timeline records each pitched event's project onset and exclusive end in integer ticks. It retains the raw source tick, duration, candidate velocity, region and note offsets. The diagnostics identify clipped events, omitted notes and regions with unresolved playback fields. The same command accepts a ZIP. Local phase notes: `prd/phases/phase-2-timeline.md`.

Track-volume curves appear in `automation.curves`, keyed by each entry’s numeric `track_id`. Each point has its original project position (`original_tick`), position in the current score (`tick`), value and source cell offsets. Offsets refer to bytes in the selected ProjectData. Region and sequence IDs identify the automation block. The samples use the project clock across trims and loops. In a project with looped regions, the Guzheng curve crosses trimmed region 72 and looped region 80, and Piano samples continue into region 84’s final half-cycle.

With no explicit view, `inspect --start-measure` and `inspect --trim-empty-leading` select timeline JSON. With `--start-measure`, the timeline records `crop.original_start_measure` and `crop.original_start_tick`, including a zero offset for measure 1. Add that tick offset to any cropped point’s `tick` to recover its `original_tick`. In 4/4 at 960 ticks per quarter, `--start-measure 17` records 61,440 ticks. The meter map determines the offset in projects with meter changes. Automatic cropping uses the same offset for notes, percussion and automation.

An exact sample at the cut keeps its source offset. Between samples, the timeline uses linear interpolation and records both contributing offsets. After the final sample it holds the last level. These boundary rules follow the experimental curve model. Before the first sample, the curve begins at that sample’s own position. Conflicting values at the same tick yield a null value and a diagnostic. Unresolved owners, malformed blocks and competing blocks for one owner are reported under `automation.diagnostics`; their bytes remain available in raw inspection.

For recognized Drummer regions, raw inspection includes `cached_hits`. Timeline JSON includes a separate `percussion` object with raw MIDI numbers, candidate velocities, source byte offsets, and project attack ticks. Its diagnostics identify excluded attacks, small early-attack adjustments and regions without a usable cache. Explicit measure cropping shifts pitched and percussion events together.

## Inspect interpreted dynamics

```sh
band2score inspect "input/<.band-file-name>.band" --dynamics --start-measure 2 --output "output/dynamics_measure_2.json"
```

The JSON includes the timeline, its crop offset, and `dynamics.tracks`. Each track lists its sounding intervals, discrete levels and hairpins. A hairpin carries its direction and both endpoints. Event `tick` and `end_tick` use the current score clock; `original_tick` and `original_end_tick` use the project clock. The source offsets and unsnapped sample positions link decisions back to the automation curve. The `decisions` array explains simplification, silence, repeated levels, small changes and ambiguous samples.

The interpreter combines overlapping pitched notes by source track ID and uses the existing percussion voices’ written hit durations. It evaluates the curve at each entrance and release, preserving changes inside sustained notes. A pitched phrase can continue across an articulation gap of at most 1/16 of a quarter note (60 ticks at 960 PPQ) if the sampled volume range across the gap is at most 4 units. This keeps a gradual hairpin continuous over articulated triplets. Larger gaps, significant changes inside a gap and ambiguous samples separate phrases. It suppresses fluctuations smaller than 10 volume units and simplifies intermediate samples with a vertical error tolerance of 4. The seven levels run from ppp to ff with thresholds at 15, 35, 55, 75, 95 and 115. At a threshold the higher level applies.

A significant transition lasting at least half the beat at its start can produce a hairpin. At 960 ticks per quarter this means 480 ticks in 4/4 and 720 ticks in 6/8, where the beat is a dotted quarter. An absent meter uses a quarter-note beat. Positions snap to sixteenths within the sounding interval. Short changes use a discrete mark, and automation during rests informs the next entrance. Use `--dynamics` to inspect the decisions behind the exported markings.

## Inspect arranged dynamics

```sh
band2score inspect "input/<.band-file-name>.band" --arranged --include-drums --measure 76 --output "output/arranged_measure_76.json"
```

Each part’s `dynamics_directions` array contains discrete levels and paired hairpin endpoints. Each direction identifies its source track and byte offsets, staff, placement, original project tick, cropped score tick, measure number and offset in ticks within that measure. Both endpoints of a hairpin carry the same `pair_id`, `start_tick` and `end_tick`. At a shared tick the order is stop, level, start. Measure filtering displays endpoints in the selected bars and retains their full pair identity. A shared barline belongs to the following measure, and the score’s closing barline belongs to the final measure.

The arranger places a direction once below staff 1. On a grand staff this puts the marking between the staves. The placement was compared in MuseScore Studio on the Guzheng diminuendo in measure 76 of the dynamics reference score. Single-staff parts use the same anchor after treble or bass overrides. Add `--include-drums` to see the percussion arrangement. The arranger follows each written hit back to its source owner and reports overlapping owners in `arrangement_diagnostics`. It omits conflicting spans and resumes the effective level when ownership becomes clear. Conversion writes these directions as native MusicXML dynamics and wedges. A hairpin can cross a barline or end at the closing barline. Percussion append uses the same writer for the new parts and preserves the existing score’s directions.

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
