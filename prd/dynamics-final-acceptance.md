# Dynamics extraction and engraving acceptance

All 86 tests passed, and technical verification passed for the five local GarageBand projects. The full M01 無可奈何 score contains 65 discrete levels and 34 hairpins. MuseScore Studio 4.7.5 imported all 65 as native dynamics and all 34 as native hairpins. The project owner reviewed the test outputs and approved them for release to dev.

## M01 reconciliation

Compared the December 8 checkout based on `c735abc`, including the articulation correction described below, with both `fixtures/M01_dynamics_experiment.json` and the saved v3 dynamics MusicXML. Reading the legacy XML with the measure cursor and offsets reproduces the JSON’s direction type, order and position in all eight reference parts. Positions below use the original 960-tick quarter-note clock. Counts in the table are levels / hairpins.

| Reference part | Final part | Reference | Final | Passage and disposition |
|---|---|---:|---:|---|
| Melody | Melody | 0 / 0 | 0 / 0 | Its automation block contains a terminator only. |
| Flute | Flute | 23 / 16 | 23 / 16 | All 55 directions agree in type and order. The stop and ending level at tick 128640 are one tick later than the legacy sounding-span clamp. |
| Strings | Strings | 23 / 13 | 23 / 13 | All 49 directions agree in type and order. Three stops and their levels use the release tick instead of one tick before it, at 218880, 238080 and 255360. |
| Piano | Piano1 | 1 / 0 | 1 / 0 | Same mf in m.33 at offset 1920. |
| Arpeggios | Piano2 | 4 / 2 | 3 / 2 | Both wedges now match all four legacy endpoints exactly. The m.85 re-entry is 74.86 after an mf of 76.16. The 1.30-unit difference falls below the 10-unit significance threshold, so the score carries mf. |
| Guzheng | Guzheng1 and Guzheng2 | 3 / 1 | 3 / 1 and 3 / 1 | Owner 132 retains the m.3 entrance and m.76 diminuendo. Its final sample at offset 1351.24 bounds the stop and mf at 1352; the experiment snapped to 1440. Separating owner 136 reveals its m.30 mf and m.75 f–crescendo–ff, which the combined legacy part omitted. |
| Drummer | Drummer | 0 / 0 | 2 / 0 | Uniquely attributable written hits receive f in m.76 (owner 148) and mf in m.83 (152). The legacy script omitted spans when regions from competing owners overlapped. |
| Drummer - Pop Songwriter | Same | 2 / 1 | 7 / 1 | The m.69–71 crescendo and ending mf match. The current score includes f in m.50, mf in m.54, then ppp, mf, f and ppp in m.57 as hit ownership changes. It carries the effective ppp to m.67. Exact simultaneous ownership conflicts remain visible in arranged diagnostics. Musical readability of the four m.57 levels is a review item. |

The reference totals 56 levels, 22 crescendos and 11 diminuendos. The final score totals 65 levels, 23 crescendos and 11 diminuendos. The additional crescendo belongs to Guzheng2.

### Correction made during acceptance

Piano2 mm.67–70 are written as continuous sixteenth-note triplets. Small separations between performed notes, including a 35-tick gap, had fragmented the volume curve and suppressed both wedges. Pitched dynamics now bridge an articulation gap of at most 1/16 of a quarter note when the range of volume values across that gap stays within the curve tolerance. At 960 PPQ those limits are 60 ticks and 4 units. The interpreter checks both interpolated boundaries and every interior sample. It preserves original note intervals, keeps conflicting samples separate and uses written hit durations for drums. The corrected Piano2 crescendo runs from 253440 to 268560, followed by the diminuendo to 269280. Synthetic cases exercise a gradual ramp over gated notes, a larger rest, and a short gap with a volume step.

## Project regressions

For each project and start measure below, exported with dynamics on and off and inspected the matching arrangement. Reading the on-export back yielded the arranged staff, placement, direction type, musical tick and wedge number for every direction. After removing only dynamics and wedge directions and normalizing indentation, the two XML trees matched, including pitches, attacks, durations, ties, voices, staves, percussion, tempo, meter, keys and crop provenance.

| Project | Full score, levels / hairpins | Crop start | Crop, levels / hairpins |
|---|---:|---:|---:|
| M01 不繫舟 | 8 / 6 | 2 | 7 / 5 |
| M01 無可奈何 | 65 / 34 | 55 | 35 / 13 |
| M09 任平生 | 2 / 0 | 2 | 2 / 0 |
| M11.5 三夢記 | 75 / 46 | 2 | 75 / 46 |
| M12 名二子說 | 8 / 3 | 88 | 2 / 0 |

- **M12 key signatures.** Used the real package and `examples/m12-key-signatures.json`. Full-score key fifths are 0, −3, −1, +1 and +3 at ticks 0, 161280, 318720, 332160 and 336000 in every pitched part. Starting at m.88 records original tick 334080, carries G major (+1) into tick 0 and changes to A major (+3) at tick 1920 in the first exported bar.
- **No volume automation.** A self-contained one-note package with a playable region and opening meter exercises the CLI without local assets. Default, explicitly enabled and disabled exports are byte-identical. Each contains the pitched note and zero dynamics or wedges.
- **Reproduction.** From the repository root, run `PYTHONPATH=src .venv/bin/python -m unittest discover -s tests`. The source-project cases run when their local inputs are present. The synthetic no-automation and articulation cases run independently.

## MuseScore review

The local review folder contains the [full M01 score](../output/dynamics-review/M01-full.musicxml) and [M01 starting at original m.55](../output/dynamics-review/M01-from-55.musicxml). Both were opened and saved as native MuseScore scores. The cropped score retained all 35 levels and 13 hairpins. A native edit and re-export of a level and a cross-bar hairpin were verified in Phase 5. The following observations are from visual inspection in 4.7.5.

| File in output/dynamics-review | Where to look in the score | Observation |
|---|---|---|
| flute-sustain-1.png | Full score, Flute mm.1–3 | The entrance in m.2 has a p–crescendo–mf under a held, tied note. The leading rest has no marking. |
| flute-reentry-1.png | Full score, Flute mm.7–9 | The complete rest in m.7 and the opening rest in m.8 are clear. The mp and crescendo begin at the m.8 note entrance and resolve to mf in m.9. |
| piano-phrase-1.png | Full score, Piano2 mm.67–71 | One crescendo continues under the triplets across system breaks, reaches f late in m.70 and returns to mf in m.71. |
| drum-handoff-1.png | Full score, Drummer - Pop Songwriter m.57 | Four separate levels sit below the staff. Their positions follow source ownership. The markings change rapidly within one bar. |
| strings-crop-1.png | Cropped score, Strings mm.1–3 (original mm.55–57) | The first held note opens mf, with a short crescendo to ff at tick 960. The crop offset is 207360 ticks. |

**Musician review complete.** On December 8, 2026, the project owner confirmed that all reviewed test outputs were good to go.

**Scope of the evidence:** The decoder recognizes the observed 16-byte volume record family in these projects. Unknown record variants and ambiguous owners remain diagnostic. Absolute fader calibration and the exact GarageBand interpolation flags remain open; the normalized curve uses the documented linear interpolation rule.
