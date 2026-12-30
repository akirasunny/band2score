# band2score local GUI implementation plan

The first release lets a musician drop one GarageBand project, confirm where the score will go, and export editable MusicXML without opening a terminal or preparing JSON. Keep the interface English-only and local. Use the [README](../README.md) and [CLI](../src/band2score/cli.py) as the conversion contract.

## Architecture

Use **Next.js with TypeScript** for the interface and **Python** for the local backend. Target macOS first. The proposed first release opens a local browser tab from a Finder launcher. Keep the CLI install independent of GUI dependencies.

| Component | Responsibility |
| --- | --- |
| `frontend/` | Next.js App Router, TypeScript and React client components for the form, drag and drop, editor feedback and job status. Build a [static export](https://nextjs.org/docs/app/guides/static-exports) with `output: 'export'`. Bundle fonts, icons and examples locally. |
| `src/band2score/gui/` | Proposed FastAPI backend with Uvicorn. Serve the built frontend and `/api/` on the same loopback origin. Own native macOS dialogs, job state, temporary files and CLI invocation. Install backend dependencies through an optional Python `gui` extra. |
| Existing CLI | Remain the authority for project decoding, musical validation, diagnostics and exclusive MusicXML writes. Run it in a child process and compare results with direct CLI runs. |

Node.js is a development and build dependency. Keep request handling in Python so the installed app can run offline without a Next.js server. During development, proxy `/api/` to the local Python process. Test the static build as part of each phase.

### Local file access and conversion

1. **Launch.** Bind to `127.0.0.1` on an available port. Open the app when ready. Restrict API access to the launched session with a random token and validate the host and browser origin. Keep cross-origin access disabled. Provide a Quit action that stops the server and cleans up session data.
2. **Select a project.** Browse invokes a native macOS picker through Python so Finder can select a `.band` package as one item or a `.band.zip` archive. Return a session-scoped project ID and display path. Keep the actual path in Python.
3. **Drop a project.** A browser drop can supply files or [directory entries](https://developer.mozilla.org/en-US/docs/Web/API/DataTransferItem/webkitGetAsEntry). Stream an archive or the package's relative file tree to a private local staging directory. Reject absolute paths, traversal, duplicate entries and multiple roots. Bound file count and total bytes. Display the original name for drops. If the browser cannot enumerate a package, explain how to use Browse. Never send project data off-device.
4. **Choose output.** Python suggests a destination from the original project name. **Change…** opens a native save dialog. Return a destination ID and display path. Accept only backend-issued IDs for local paths. A browser download alone would lose the agreed destination and collision checks.
5. **Convert.** Submit project and destination IDs, typed options and optional JSON text to `POST /api/jobs`. Python validates the request and builds an argument list from supported options. Never accept arbitrary command arguments. Return a job ID and poll `GET /api/jobs/{id}` for state, diagnostics and result. Scope report and Finder actions to that job.
6. **Clean up.** Keep staged inputs available for retry until project replacement or shutdown. Remove per-job configuration files after the worker exits. Preserve user projects, chosen exports and CLI error reports.

## Proposed first screen

Keep the reference's single-panel layout, prominent drop target, collapsed advanced settings, full-width action and offline footer. Give the destination the space occupied by the reference's format selector. MusicXML is the only export format.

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

Show the example destination only after selecting a project. Replace the drop prompt with the project name and a **Change project** action. Show the full destination and the source path when available. Disable conversion until the form is valid and explain any blocking issue beside its field.

The reference's tempo/key and readability checkboxes would imply independent switches the converter lacks. Explain that detected tempo, meter and key changes are applied automatically. Offer rhythm resolution and staff overrides for specific engraving choices. Keep leading measures by default so the first export matches a plain `band2score convert`.

## Controls that need no JSON

| Placement | English control and default | Conversion behavior |
| --- | --- | --- |
| Main | **Save MusicXML to** · suggested filename | Strip `.band.zip` or `.band`, add `.musicxml` and have Python pass the selected absolute path via `--output`. Propose `~/Music/band2score/` for desktop launches so the user can predict the location regardless of working directory. |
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
| Non-empty array for metadata or non-empty object for either mapping | Send the original text as a string. Python writes it verbatim to a temporary UTF-8 JSON file and passes its absolute path to the CLI. |

Skip validation and file creation for a disabled kit map. Preserve decimal precision by avoiding JSON reserialization. Keep temporary files until the worker exits, then remove them on success or failure. Also clean up if the worker fails to launch. Leave musical validation to [metadata](../src/band2score/timeline/metadata.py), [arrangement](../src/band2score/normalization/arrangement.py) and [percussion](../src/band2score/normalization/percussion.py).

### CLI behavior after Phase 0

| File contents | Metadata overrides | Staff overrides | Kit map |
| --- | --- | --- | --- |
| Flag omitted | Default | Default | Default |
| Empty file | Error | Error | Error |
| Whitespace only | Error | Error | Error |
| `[]` | Default | Error | Error |
| `{}` | Error | Default | Default |
| JSON `null` | Error | Error | Error |
| Literal `None` | Error | Error | Error |

“Default” means the export matches the baseline MusicXML byte for byte. Before Phase 0, metadata and staff overrides silently accepted JSON `null` while kit maps rejected it. A blank editor works because the GUI omits the flag. Passing a blank file directly to the CLI fails JSON parsing.

## Delivery phases

### 0. CLI configuration validation (complete)

- [x] Reject explicit top-level `null` in the CLI loader with the option name and expected type. Preserve omitted flags, valid empty containers and internal Python defaults.
- [x] Cover all seven supported command and option combinations in [CLI regression tests](../tests/test_cli_config.py) and document the [migration from null](../README.md#empty-configuration-files).

**Exit check passed.** The full suite passed with 19 fixture-dependent skips. On both `M01_TBD.band` and `M08_TBD.band`, exports with all three empty configurations matched the default exports byte for byte and included cached Drummer hits.

### 1. Prove the Next.js and Python conversion path

Build one page with Browse, drop, the suggested destination, Change and Convert. Add a local Python launcher and implement the selection and job flow above for default conversions. Keep this phase focused on proving file access and conversion. Defer additional controls and styling to Phase 2.

Run the installed interpreter with `-m band2score.cli convert` without a shell. Use a writable per-user working directory outside the source package for the CLI's relative `logs/` folder. Pass absolute paths. Capture stdout, stderr and exit status separately. Keep the API responsive while the job runs.

**Exit checks**

- On macOS, select a real package and archive through both Browse and drop. Test spaces and non-ASCII names. Record browser support for package drops and verify the Browse fallback where necessary.
- Compare all successful exports byte for byte with direct CLI runs at fresh destinations. Confirm the displayed destination matches the written file and staged inputs are removed on shutdown.
- Test argument generation, invalid session IDs, unsafe drop paths, worker failure and status polling. Check that an unrelated browser origin cannot start a job.
- Launch the static build offline without Node.js. Verify a separate CLI-only installation works without frontend assets or backend dependencies.

**Phase 1 verification.** The [source checkout launcher](../README.md#local-gui-prototype-for-macos) serves the static build directly. Headless Chrome dropped local copies of `M01_ANOR.band` and its archive with spaces and Unicode names. With external browser requests blocked and Node.js absent from the launcher's PATH, both exports matched the CLI-only installation byte for byte. Quit stopped the service. [API tests](../tests/test_gui.py) exercise picker results, staging, invalid requests and failed conversions.

**Remaining manual check.** The native picker script compiled, and automated tests substituted picker responses. On macOS, use Browse to select the package as a single Finder item and then the archive. Check Cancel, choose a fresh destination with Change, and compare each export with the CLI. A Finder launcher remains part of Phase 4.

### 2. Complete the conversion form (implemented)

Build the main controls and both non-JSON advanced settings. Accept one project at a time. Reject unsupported drops, destinations inside the resolved source package and existing files. Offer a fresh numbered filename on collision and let the user confirm it. Keep the CLI's final exclusive write check for files created after validation.

Run one job at a time. Freeze inputs while running, show indeterminate progress and keep the window responsive. On success, offer **Reveal in Finder** and expandable diagnostics for timing adjustments, exclusions and percussion warnings. On failure, retain the form, show the error and offer **Show report** when the CLI supplies a path. Resolve relative report paths in Python against the child working directory. Preserve raw output if no report is available.

**Exit check.** Exercise all start modes, three grids, dynamics off, pitched-only and an unavailable cache. Verify that failed automatic trimming suggests a specific measure, missing caches require an explicit skip decision, and a late filename collision leaves the existing file untouched. Retry successfully without reselecting the source.

**Verification.** Headless Chrome exports matched direct CLI output for a specific measure with a 1/32 grid, pitched-only and dynamics off, automatic trimming with a 1/8 grid, and a 1/16 retry after explicitly skipping an unavailable Drummer track. The retry used a temporary copy with one missing cache. The API tests also cover a late filename collision and validate the Finder command with a mocked launch. Confirm the visible Finder selection during manual macOS testing.

### 3. Add inline JSON editors and file import (implemented)

Implement the three editors in TypeScript. Validate syntax and container type in the browser and repeat these checks in Python before creating temporary files. Keep the original editor strings through the API to preserve fractional values. Expand the affected section on errors. Show which settings will be applied before conversion, especially when a kit map is disabled by pitched-only mode.

**Exit check.** Compare typed and imported configurations with direct CLI exports individually and together. Cover a meter override followed by a crop, a fractional-measure key, a grand staff and a custom hit. Verify omitted flags for blank, reset and disabled settings. Test unreadable imports, malformed JSON, `null`, wrong shapes, unknown tracks and inline corrections on retry. Confirm that imports remain unchanged on disk, temporary files are cleaned up and changing projects clears previous overrides.

**Verification.** In headless Chrome, typed and imported overrides matched the direct CLI byte for byte in all eight comparisons (each editor separately and all three together). The checks used a cropped project, fractional tempo and key positions, a grand staff and a custom Drummer hit. Additional checks covered unreadable UTF-8, disabled kit maps, correction after a track-name error, unchanged imports and project reset. The API suite checks temporary file cleanup after success, CLI failure and launch failure.

### 4. Verify and distribute the first release

Test keyboard-only operation, focus order, readable errors, long filenames and narrow browser windows with Advanced expanded. Package the static export, Python backend, native dialog support and conversion worker together. Test launch and quit from Finder without a development environment. Provide a packaged worker entry point since a bundled executable may not support Python's `-m` invocation. Document installation, launch, browser support, local data handling and troubleshooting alongside the CLI.

**Exit check.** Run `python -m unittest discover -s tests -v` for the CLI and backend. From `frontend/`, run the planned `npm run lint`, `npm run typecheck`, `npm test` and `npm run build` scripts. Exercise the packaged app offline, including retry, session cleanup and package/archive comparisons. Open representative exports in MuseScore Studio and check part inclusion, measure starts, staff layout, dynamics and editability. Verify repeat exports to fresh paths are identical and source packages remain unchanged.

### Phase 4 local acceptance

The [macOS build](../README.md#build-and-verify-the-macos-archive) produces an ad-hoc signed ZIP for the build architecture. Version 0.1.0 was tested on Intel macOS. Developer ID signing, notarization, native Apple Silicon and Safari remain unverified.

- **Packaged app.** macOS Launch Services opened the extracted app with `--no-browser` and a system-only PATH. Headless Chrome with external requests blocked exercised keyboard focus, invalid JSON correction, a 320-pixel viewport, a long Unicode filename, unknown-track failure, report display, retry, package and archive drops, Quit and staging cleanup. Default browser handoff remains a manual check.
- **Conversion.** Seven non-empty packages and the M01 archive each matched the checkout CLI byte for byte on both runs. Both empty projects reported no pitched parts. Source hashes and symlink targets stayed unchanged. A measure-2 crop with a grand staff override matched the CLI and a repeat write to the occupied path failed safely.
- **MuseScore Studio.** Imported the M01 pitched score, M01 with percussion, its cropped variant and M11.5 into native MSCZ files. Part names, staff and measure counts, notes, dynamics and hairpin counts matched the exports. The cropped M01 score retained nine parts and eleven staves while going from 87 to 86 measures. The flute entrance in measure 2 moved to measure 1. The M01 pitched piano part has high ledger lines under automatic staff selection. Review the clef or use a staff override for that passage.

**Fixture coverage.** Temporary aliases in an isolated test tree enabled the 19 legacy tests skipped by the normal checkout. All 102 Python tests passed with these names. No original projects were renamed.

| Current input | Legacy name |
| --- | --- |
| `M01_TBD.band` | `M01 無可奈何_score.band` |
| `M01_ANOR.band` | `M01 不繫舟_score.band` |
| `M11.5_TBD.band` | `M11.5 三夢記_score.band` |
| `M12_ANOR.band` | `M12 名二子說_score.band` |

Optional additional coverage would come from a project saved with an unavailable Drummer cache, one with unresolved playback that blocks automatic trimming, and a project with a source meter or key change and a known reference position. Current tests use modified copies, synthetic events or overrides for these cases.

## Follow-up workflows

Prioritize a track-based staff editor if users struggle to discover names. Populate it from `inspect --arranged` and generate the same override mapping for the current job. Keep raw inspection and detailed timing analysis in the CLI initially.

Treat `append-drums` as a separate future workflow. It needs an existing uncompressed score-partwise MusicXML file, matching crop and meter, and a fresh destination. Explain that disabling dynamics affects only newly appended parts. Surface alignment failures before offering a retry.
