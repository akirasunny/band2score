# Phase 0 audit and reproduction baseline

On branch `dev`, the five legacy scripts reproduced all four stages of the 無可奈何 MusicXML reference chain twice in separate temporary directories. The raw parser output also repeated byte for byte between runs. The historical raw snapshot differs in provenance fields. Matching XML establishes a migration baseline for this project only. The user accepted the musical content and rejected aspects of its notation.

## Reproduce from the repository root

Python 3.13.13 on macOS. These five scripts use the standard library. The ZIP below is built from the local package to satisfy the append script's fixed filename. It does not establish support for other archive layouts. The key override reproduces the reference's one-flat minor key.

```bash
set -eu
repo=$PWD
proj="$repo/input/M01 無可奈何_score.band"
work=$(mktemp -d)
cp phase_0_scripts/*.py "$work/"
cd "$work"
python3 -B band_binary_parser.py "$proj" -o raw.json
python3 -B band_score_v02.py "$proj" -o v1.xml --fifths -1 > pitched.log
python3 -B fix_arpeggio_tuplets.py v1.xml "$proj" v2.xml
python3 -B notation_normalization.py "$proj" M01_無可奈何_v3.musicxml
python3 -m zipfile -c 'M01 無可奈何_score.band.zip' "$proj"
python3 -B add_drummer.py
cmp v1.xml "$repo/fixtures/M01_v1.musicxml"
cmp v2.xml "$repo/fixtures/M01_v2.musicxml"
cmp M01_無可奈何_v3.musicxml "$repo/fixtures/M01_v3.musicxml"
cmp M01_無可奈何_v3_drums.musicxml "$repo/fixtures/無可奈何 v3_drums.musicxml"
```

## Extraction evidence

- The directory loader selects `Alternatives/000/ProjectData` by path. Its first four bytes are `23 47 c0 ab`. Root `projectData` starts with XML bytes `3c 3f 78 6d`. There is no independent active-alternative selection test in the loader.
- The parser reports 27 pitched candidate regions, 1,598 note records and zero warnings. Comparing regions and notes in stored order against `wukenahe_parser.json`, all region IDs, names, candidate timeline fields, note counts, source ticks, durations, pitches and candidate velocities match exactly. All 27 sequence IDs, region offsets and sequence offsets differ. All 1,598 note offsets differ. The first mismatch is region 36, current sequence 42 at byte 793522 versus saved sequence 111 at byte 794995. Preserve both versions of the evidence.
- The relaxed decoder in the Drummer script finds six regions with 137, 43, 54, 65, 34 and 9 candidates respectively (342 total). Its playback-window filter retains 178 of 180 Drummer attacks and all 162 Pop Songwriter attacks. Rounding to a sixteenth and grouping pitches in sets produces 169 and 161 written hits. The append script explicitly compares the six original parts; the complete eight-part result also matches the reference. The ten collapsed hits need individual collision diagnostics before this policy is reused. Pitch 33 remains provisionally unmapped.
- The parser returns 16 nonzero-length automation payloads. Eight exceed 16 bytes, including a 32-byte block. Length alone cannot establish which blocks contain control points. All 16 lengths match the corresponding entries in `M01_automation_raw.json`, but all 16 byte strings differ. The first current payload starts `f1000000ffffff3f`; the saved payload starts `00000000f1000000`. Investigate record alignment and source revision before interpreting points or assigning tracks. No dynamics were generated.

## Musical checkpoints

Counts below are written XML pitch or unpitched elements, including chord notes and tied fragments. Tempo counts are playback marks. Use exact comparisons for raw fields and reconstructed positions where verified. For later quantized comparisons, retain per-event timing deltas and document a passage-specific tolerance before accepting differences.

| Reference | Observed score baseline | Regression check and evidence limit |
|---|---|---|
| 名二子說 v5 | 94 measures per part, 18 tempo marks. Melodies 120, Flute 61, Strings 61, Guzheng 55, Piano1 223, Piano2 432, Koto 44. | Accepted score. Piano2 has G/F staves and one written rest in m.92; inspect that bar for redundant rests after migration. Koto has an F clef. Check the halfway key changes in mm.87–88 (one sharp, then three sharps) with a measure cursor. Compare all tempo positions and the seven-part roster. Deleted-track identity requires source evidence. |
| 三夢記 v2 | 60 measures, 3 tempo marks. Harp 222, Piano 775, Strings 35, Erhu 148, Guzheng 143, Flute 77. Both Harp and Piano already have single treble staves in this file. | Notes accepted. Compare repeated phrases and check that the first six source measures are removed consistently, including the tempo in the new opening. Snapshot has 30 regions and 494 notes. Source-level crop and loop placement await the project. |
| 無可奈何 v3_drums | 87 measures, 9 tempo marks. Melody 289, Flute 64, Strings 102, Piano 436, Guzheng 657, Arpeggios 220; drum hits 169 and 161. | Preserve Arpeggios triplets: 24 time-modified notes in each of mm.67–74 and 85, three in m.75. Review pitched parts for excessive same-note ties in mm.17–20 and from m.21, and fragmented rhythms/beaming in mm.81–82. Distinguish genuine reattacks using the raw timeline. |
| 不繫舟 | 95 measures, 5 tempo marks. Melody 178, Piano 533, Bass 93. At m.73 these parts contain 4, 5 and 1 pitched elements respectively. | Earlier misalignment was reported from m.73. Compare onsets on both sides of that bar against source-region boundaries when available. The saved score supplies a checkpoint, not proof of correct placement. |

Only 無可奈何 has a supplied source package. No historical ZIP or standalone timeline JSON was found. The score script produces a fresh timeline-like sidecar, `v1.xml.json`, in the temporary directory. MuseScore 4.7.5 is installed; visual comparison and musician review remain pending for the notation phases.

## Legacy scripts and migration risks

| Script | Input → output | Behavior to isolate |
|---|---|---|
| band_binary_parser.py | Directory, ZIP or raw data → parser JSON | Scans marker pairs in narrow windows, skips unmatched records, filters Drummer by name. Scaled region fields, origin 38400 and 960 ticks per quarter remain candidates. Validate lower and upper bounds before unpacking. |
| band_score_v02.py | Project and explicit key → pitched XML and JSON sidecar | Reads other offsets (q−91, q−255, q−311), rejects loop flag 22 and merges by track name. Six named parts, 4/4, fixed pitch split and set-based deduplication can hide losses. Tempo scan assumes a matching marker. |
| fix_arpeggio_tuplets.py | Pitched XML and project → revised XML | Re-extracts notes, replaces specific measures, drops sub-20-tick tails and asserts fixed slot counts. Preserve the passage and inspect boundary ties into mm.76 and 86. |
| notation_normalization.py | Project → normalized pitched XML | Replaces the score writer's duration splitter at runtime, rounds eligible endpoints within 35 ticks, calls the tuplet patch, adds quarter-beat beams and checks 3840-tick cursors. |
| add_drummer.py | Hard-coded ZIP and six-part XML → appended XML | Executes a modified copy of the parser function, repeats region-offset logic, assigns IDs from 7 and uses a provisional kit table. Uses pitch sets after rounding and does not retain velocity in the appended hits. |

The fixture directory also contains historical dynamics, consolidation and respelling variants. The dynamics experiment assumes track links and controller units. The two XML consolidation experiments depend on lxml, and v2 imports the first by filename. Treat these as comparison material only.

## Phase 1 handoff

1. Use the reproduced project as the first directory/ZIP parity test. Add synthetic ambiguous, truncated and malformed inputs for project selection and record bounds.
2. Verify the region/sequence references, endian widths, tick origin and low bits against source bytes. Compare the two length decoders at a trimmed boundary and a non-grid-aligned position. Obtain a looped source before generalizing loop flags or track ownership.
3. Preserve offsets scoped to the source hash. Compare musical fields separately from volatile identifiers. Account for all 342 candidate drum hits through clipping and collisions. Investigate the automation payload boundary independently.
4. Follow the agreed parser, timeline, normalization and MusicXML package boundaries. Add optional MIDI export when scheduled. Keep song-specific passages in regression fixtures and retain the legacy workflow until replacements pass.

## Input fingerprint manifest

SHA-256 over file contents. The package is identified by its member paths and hashes. To regenerate from the repository root, run `find input phase_0_scripts fixtures -type f ! -name .DS_Store -exec shasum -a 256 {} + | LC_ALL=C sort -k2`.

```text
2a58f7829bec1340d50c430c2fa9ad0d6d7d88a6f2d1c638b24a82594aa7c72c  fixtures/M01_%E7%84%A1%E5%8F%AF%E5%A5%88%E4%BD%95_v3_drums_dynamics.musicxml
9b4bfbb56cae49f251011273c8f5eae29d44c762cd2c4fc2bb18d17e05a94438  fixtures/M01_%E7%84%A1%E5%8F%AF%E5%A5%88%E4%BD%95_v4_consolidated.musicxml
9f037e155c5d65f24013d069dcf9e982058c5fea14cc8c37c8f770da1788aa30  fixtures/M01_%E7%84%A1%E5%8F%AF%E5%A5%88%E4%BD%95_v5_respelling.musicxml
29b2997eee8d4d712577ee1b22ac795f2e22d55e62f1e2d6bdc712e10c86caaa  fixtures/M01_automation_raw.json
6f0b083ebca55b1ed70cf42a05c4043c05327877e761165bc3aed94a0d9dcfd9  fixtures/M01_dynamics_experiment.json
38edb154893cd79355f54a7d01b0cfe8bf3f988bff8009a3d2ded389784c5918  fixtures/M01_v1.musicxml
38d5e99d279edd19f20e1bd1579b87a53b2ec69f6d8e2107a76b9e89b78967d8  fixtures/M01_v2.musicxml
8fbbc468e217883bc2679e7395fee3f62c4e5a3d25fbd6e0f79093bc7de9851e  fixtures/M01_v3.musicxml
0874986d3258058ebf5945fdb17962d1fc5eb98d53b1598d02f2de72eb22b75e  fixtures/consilidate_notation.py
6bc31e42ef5e2f87d700e7e6d51473ff441c9c1c4c1c677cb79a895433427336  fixtures/consolidate_notation_v2.py
777d2b689c3644fea215462e1740bbc17d404df2c1bd42a9d8edb7bbbad6c7bf  fixtures/experiment_dynamics.py
0bc960b7cf078cd9b88c5929bfc0191bc3773295ea4e16a6b088fa0e4c62c848  fixtures/sanmeng_parser.json
9bafdb367ab1d5eaa3fdc97001d5da9c2e3fe72b6176e430b567c03e315a8c6b  fixtures/wukenahe_parser.json
d99a82acd14b4414c541cfa1c3857ea410496f92fbcbb441f743a2eaa26eac11  fixtures/三夢記 v2.musicxml
40387950e3ecd59de000df133f44503f3c979b7b40deb821e8487e03e7c43bb0  fixtures/不繫舟.musicxml
22283393e067fad9c3e1dae94907a2e3b26796bfd3823aae80d95bcd9ceb3898  fixtures/名二子說 v5.musicxml
7dd38348a3af77fbdd6fb7e64449c8990ac834697b0322eecfe159acdfdd2dfb  fixtures/無可奈何 v3_drums.musicxml
f91ba168d26441b891bc1832cd029d435035f3ba5d003113d52c141108f3e0c8  input/M01 無可奈何_score.band/Alternatives/000/DisplayState.plist
9e6525af36f6cf7f2c76ef199e1546d2d7ada4be7458f09e657d8289ba4a1fb4  input/M01 無可奈何_score.band/Alternatives/000/DisplayStateArchive
42fabfeee307b44eda5163d2f7f26de3ca950e54393b97fd53de0c9257ff5711  input/M01 無可奈何_score.band/Alternatives/000/MetaData.plist
351641056bdc9ee68aa6ce415ae2f3fcdd98a0779f6baf5193eedb07c1e4e4b7  input/M01 無可奈何_score.band/Alternatives/000/ProjectData
d245297d89407689a0e3bf6698425976359f714c87df03d3f210fe407b6e2408  input/M01 無可奈何_score.band/Alternatives/000/WindowImage.jpg
0af37f333d5471d3030d3d885ac8960484c38678af87fc0c71e3b74435e0a753  input/M01 無可奈何_score.band/Resources/ProjectInformation.plist
b8abb99c1c6e208293ced2a8246573331794a31a4ee0dbdbd8e313ba8f3eae66  input/M01 無可奈何_score.band/projectData
58378f80eca0d7766343f1205b75c9db81b7d69a15c37ba26e04d572be8de0f4  phase_0_scripts/add_drummer.py
3d03f7a889f89b165900f0037625142e9610e12cef29a7692cd69b615b01c504  phase_0_scripts/band_binary_parser.py
be9e4a7594fe48f416ff81f5ba33c4bfed34edfda2efc316984ad2ddd7ef4300  phase_0_scripts/band_score_v02.py
41758e4e2da1b31d99cbbd5f3fc141b6c1ec8cf901ea22b364d72107bad5fe4c  phase_0_scripts/fix_arpeggio_tuplets.py
b2fb42af63b58ac11c79e5671f7233cb5d3be5cf18633b156fb5d57aa6e89aba  phase_0_scripts/notation_normalization.py
 ```
