# band2score desktop GUI implementation plan

The first release lets a musician drop one GarageBand project, confirm where the score will go, and export editable MusicXML without opening a terminal or preparing JSON. Keep the interface English-only and local. Use the [README](../README.md) and [CLI](../src/band2score/cli.py) as the conversion contract.

## Proposed first screen

Keep the reference's single window, prominent drop target, collapsed advanced settings, full-width action and offline footer. Give the destination the space occupied by the reference's format selector. MusicXML is the only export format.

```text
♫  band2score
   GarageBand to MusicXML

┌─────────────────────────────────────────────────────┐
│          Drop a GarageBand project here             │
│            .band or .band.zip   [Browse…]           │
└─────────────────────────────────────────────────────┘

Save MusicXML to   [ ~/Music/band2score/Song.musicxml ] [Change…]

Start at           [ Beginning of project ▾ ]
☑ Include Drummer tracks
☑ Export dynamics and hairpins

▸ Advanced settings

[                   Convert to MusicXML                   ]
           Processed locally · No internet required
```

Show the example destination only after selecting a project. Replace the drop prompt with the project name and a **Change project** action. Keep the full source and destination paths accessible. Disable conversion until the form is valid and explain any blocking issue beside its field.

The reference's tempo/key and readability checkboxes would imply independent switches the converter lacks. Explain that detected tempo, meter and key changes are applied automatically. Offer rhythm resolution and staff overrides for specific engraving choices. Keep leading measures by default so the first export matches a plain `band2score convert`.

## Controls that need no JSON

| Placement | English control and default | Conversion behavior |
| --- | --- | --- |
| Main | **Save MusicXML to** · suggested filename | Strip `.band.zip` or `.band`, add `.musicxml` and pass the displayed absolute path via `--output`. Propose `~/Music/band2score/` for desktop launches so the user can predict the location regardless of working directory. |
| Main | **Start at** · Beginning of project | One choice among beginning (no flag), first occupied measure (`--trim-empty-leading`) and specific measure (`--start-measure N`). Show a required integer ≥ 1 only for the last choice. Count original project measures, including meter changes. |
| Main | **Include Drummer tracks** · on | Default includes cached performances. Off sends `--pitched-only`. Disable and omit both percussion-only options while off. |
| Main | **Export dynamics and hairpins** · on | Off sends `--dynamics=False`. Explain that markings depend on usable track-volume automation. |
| Advanced | **Rhythm grid** · 1/16 | Offer `--quantize` values 1/8, 1/16 and 1/32 for pitched rhythms. Local triplet detection stays automatic. |
| Advanced | **Skip unavailable Drummer tracks** · off | Only send `--omit-unavailable-drums` after explicit selection. Explain that one unusable region can exclude the entire track. Identify omissions in the result. |

## Advanced settings that require JSON

Give each setting an expandable inline JSON editor with **Choose…**, **Reset** and **Show example**. Start metadata at `[]` and both mappings at `{}`. Count only enabled, non-empty configurations in the collapsed heading.

| Editor | CLI option | Guidance shown beside the editor |
| --- | --- | --- |
| Tempo, meter and key | `--metadata-overrides` | Array of events on the original timeline. Use ticks for tempo and meter. Keys also accept original measure positions such as `"87.5"` for halfway through bar 87. [Example](../examples/m12-key-signatures.json) |
| Staff layouts | `--staff-overrides` | Map exact pitched track names from `inspect --arranged` to `treble`, `bass` or `grand`. Unlisted tracks keep inferred layouts. [Example](../examples/staff-configuration.json) |
| Drummer kit map | `--kit-map` | Map discovered Drummer names to MIDI number strings and printed instrument properties. This changes notation while retaining source MIDI numbers. Available only when including Drummer tracks. [Example](../README.md#append-drummer-parts) |

**Choose…** imports a UTF-8 file into the editor. Show the source filename and leave the original file untouched. Use the visible text on retry, even if the file has changed on disk. **Reset** restores the initial empty structure and clears the filename. Switching projects clears all three editors.

| Enabled editor content | GUI behavior |
| --- | --- |
| Untouched default, blank text, whitespace or the expected empty structure | Omit the flag and create no file. Compare parsed structures so formatting alone has no effect. |
| Malformed JSON, `null` or the wrong top-level type | Block conversion and show an inline error. Include line and column for syntax errors and the expected type for shape errors. |
| Non-empty array for metadata or non-empty object for either mapping | Write the editor text verbatim to a temporary UTF-8 JSON file and pass its absolute path to the CLI. |

Skip validation and file creation for a disabled kit map. Preserve decimal precision by avoiding JSON reserialization. Keep temporary files until the worker exits, then remove them on success or failure. Also clean up if the worker fails to launch. Leave musical validation to [metadata](../src/band2score/timeline/metadata.py), [arrangement](../src/band2score/normalization/arrangement.py) and [percussion](../src/band2score/normalization/percussion.py).

### Current CLI behavior before Phase 0

| File contents | Metadata overrides | Staff overrides | Kit map |
| --- | --- | --- | --- |
| Flag omitted | Default | Default | Default |
| Empty file | Error | Error | Error |
| Whitespace only | Error | Error | Error |
| `[]` | Default | Error | Error |
| `{}` | Error | Default | Default |
| JSON `null` | Default | Default | Error |
| Literal `None` | Error | Error | Error |

“Default” means the export matched the baseline MusicXML byte for byte in local `convert` checks on `M01_ANOR.band`. This project exercised kit-map validation but had no exported percussion. A blank editor works because the GUI omits the flag. Passing a blank file directly to the CLI fails JSON parsing.

## Delivery phases

### 0. Blocking TODO before GUI development

- [ ] **Resolve inconsistent handling of top-level JSON `null` before starting Phase 1.** [Timeline placement](../src/band2score/timeline/placement.py) and [staff arrangement](../src/band2score/normalization/arrangement.py) treat decoded `None` as an omitted argument. [Percussion](../src/band2score/normalization/percussion.py) rejects it. Reject explicit `null` consistently when loading CLI configuration files, with an error naming the option and expected type. Preserve omitted flags, valid empty containers and internal Python defaults.
- [ ] Add regression tests for the table above across applicable `convert`, `inspect` and `append-drums` options. Update the README to document the accepted empty values and the change for existing `null` files.

**Exit check.** All three options reject explicit `null`. Verify that omitted flags and correctly typed empty containers still produce equivalent results, including on a project with cached Drummer hits. Run the full test suite before GUI work begins.

### 1. Prove the desktop conversion path

Target macOS first. Prototype PySide6 as an optional GUI dependency for native file dialogs, drag and drop and asynchronous process handling. Keep the current Python 3.11+ CLI install independent. Add a separate GUI entry point and a testable function that turns form state into an argument list.

Run the installed interpreter with `-m band2score.cli convert` in a child process without a shell. Set a writable per-user working directory outside the source package for the CLI's relative `logs/` folder. Pass absolute paths for every file. Capture stdout, stderr and exit status separately. Keep conversion logic and exclusive file creation in the CLI.

**Exit check.** Select a real Finder package as one item and an archive through both Browse and drop. Verify spaces and non-ASCII paths. Compare each output byte for byte with its direct CLI equivalent at a fresh destination. Verify that CLI-only installs still run without the toolkit.

### 2. Ship the basic conversion window

Build the main controls and both non-JSON advanced settings. Accept one project at a time. Reject unsupported drops, destinations inside the resolved source package and existing files. Offer a fresh numbered filename on collision and let the user confirm it. Keep the CLI's final exclusive write check for files created after validation.

Run one job at a time. Freeze inputs while running, show indeterminate progress and keep the window responsive. On success, offer **Reveal in Finder** and expandable diagnostics for timing adjustments, exclusions and percussion warnings. On failure, retain the form, show the error and offer **Show report** when the CLI supplies a path. Resolve relative paths against the child working directory. Preserve raw output if no report is available.

**Exit check.** Exercise all start modes, three grids, dynamics off, pitched-only and an unavailable cache. Verify that failed automatic trimming suggests a specific measure, missing caches require an explicit skip decision, and a late filename collision leaves the existing file untouched. Retry successfully without reselecting the source.

### 3. Add inline JSON editors and file import

Implement the three editors and validation above. Expand the affected section on errors. Show which settings will be applied before conversion, especially when a kit map is disabled by pitched-only mode.

**Exit check.** Compare typed and imported configurations with direct CLI exports individually and together. Cover a meter override followed by a crop, a fractional-measure key, a grand staff and a custom hit. Verify omitted flags for blank, reset and disabled settings. Test unreadable imports, malformed JSON, `null`, wrong shapes, unknown tracks and inline corrections on retry. Confirm that imports remain unchanged on disk, temporary files are cleaned up and changing projects clears previous overrides.

### 4. Verify and distribute the first release

Test keyboard-only operation, focus order, readable errors, long filenames and a small window with Advanced expanded. Document installation and launch alongside the CLI. For a standalone macOS build, provide a packaged worker entry point and test it from Finder without a development environment. A bundled executable cannot be assumed to support Python's `-m` invocation.

**Exit check.** Run `python -m unittest discover -s tests -v` with the new argument and state tests. Repeat the package and archive comparisons offline from the distributed app. Open representative exports in MuseScore Studio and check part inclusion, measure starts, staff layout, dynamics and editability. Verify that repeat exports to fresh paths are identical and that source packages remain unchanged.

## Follow-up workflows

Prioritize a track-based staff editor if users struggle to discover names. Populate it from `inspect --arranged` and generate the same override mapping for the current job. Keep raw inspection and detailed timing analysis in the CLI initially.

Treat `append-drums` as a separate future workflow. It needs an existing uncompressed score-partwise MusicXML file, matching crop and meter, and a fresh destination. Explain that disabling dynamics affects only newly appended parts. Surface alignment failures before offering a retry.
