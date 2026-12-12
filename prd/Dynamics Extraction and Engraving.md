# Post-MVP Feature: Dynamics Extraction and Engraving

The band2score MVP has been completed. The next phase is to extract volume automation from GarageBand projects and translate it into musically meaningful, human-readable dynamics markings in exported MusicXML scores.

Use the legacy experimental implementation as a behavioral baseline rather than introducing another standalone post-processing script.

## 1. Preliminary Investigation

Before implementing the feature:

- Review the current package architecture, PRD, implementation plan, and automation inspection functionality.
- Locate and review the legacy `experiment_dynamics.py`, binary parser, and associated automation JSON snapshots, if available.
- Identify which parts of automation extraction are already supported by the current parser.
- Compare the legacy implementation with the current timeline, normalization, notation, arrangement, and MusicXML export models.
- Identify interactions with region offsets, loops, measure cropping, meter changes, key signature changes, and multi-staff arrangements.

Produce a short technical investigation and implementation plan for review before modifying production code.

## 2. Objective

Convert GarageBand volume automation curves into conventional musical dynamics:

- Discrete dynamics: `ppp`, `pp`, `p`, `mp`, `mf`, `f`, and `ff`.
- Crescendo and diminuendo hairpins.
- Appropriate starting and ending dynamics for gradual transitions.

The objective is readable musical notation, not a lossless graphical reproduction of the automation curve. Do not generate a marking for every automation event.

## 3. Automation Extraction

The previous experimental approach reportedly used the following candidate binary representation:

- Record size: 16 bytes.
- Timestamp scaling: raw timestamp divided by 2^16.
- Volume scaling: raw volume divided by 2^24.

These are provisional experimental parameters, not an official GarageBand format specification. Verify them against the legacy implementation, current parser, and available source projects before relying on them. If the legacy script is unavailable, report that limitation rather than assuming these values are correct.

Preserve raw automation records and source provenance for inspection and debugging. Resolve events onto the appropriate project timeline and associate them with the correct instrument tracks. Do not assume all automation payloads represent volume. Report unsupported or ambiguous types through diagnostics.

## 4. Dynamics Interpretation

### 4.1 Curve Simplification

Simplify curves before generating notation:

- Remove redundant intermediate points and insignificant fluctuations.
- Preserve meaningful local peaks and valleys and abrupt transitions.
- Preserve the direction and approximate duration of meaningful gradual transitions.

Use the following provisional defaults as a starting point, subject to verification against the legacy implementation:

| Parameter | Default |
|---|---:|
| Curve simplification tolerance | 4 volume units |
| Minimum significant volume change | 10 volume units |
| Minimum hairpin duration | Half a beat |
| Dynamics position quantization | 1/16 note |

The earlier experimental values were reported as 480 ticks for minimum hairpin duration and 240 ticks for quantization. Verify the intended musical durations and tick resolution before adopting them; do not hardcode tick counts. Keep thresholds configurable internally.

### 4.2 Stable Volume

- Generate an appropriate discrete dynamics marking when necessary.
- Maintain effective dynamics until a meaningful change occurs.
- Suppress consecutive identical markings.
- Do not repeat markings at every measure boundary or note onset.

### 4.3 Abrupt Volume Changes

- Represent step-like or block-like transitions with a discrete marking at the new volume level.
- Do not generate hairpins for effectively instantaneous transitions.
- Avoid artificial gradual transitions.

### 4.4 Gradual Volume Changes

Represent meaningful ramps as **starting dynamics + hairpin + ending dynamics**.

For increasing volume, emit the starting dynamics when necessary, start a crescendo, stop it at the end of the transition, and emit the ending dynamics when necessary. Apply equivalent logic to diminuendos.

Only generate a hairpin when:

- The change exceeds the configured significance threshold.
- The transition meets the minimum duration requirement.
- Quantized start and end positions are distinct.

Adjacent ramps with the same direction may be consolidated when this preserves musical intention. Do not merge across meaningful direction changes or abrupt discontinuities.

### 4.5 Dynamics Level Mapping

Map normalized volume values to conventional dynamics levels. Reuse the experimentally established mapping from the legacy implementation where appropriate. Keep the mapping centralized and configurable. Do not assume automation values correspond directly to MIDI velocity or a standardized acoustic loudness scale.

### 4.6 Musical Context

- Avoid unnecessary markings in silent passages.
- Account for sounding intervals of the instrument.
- Preserve automation changes affecting sustained notes.
- Ensure effective dynamics at the beginning of a cropped score reflect the automation state at the crop boundary.
- Avoid excessive markings caused by short fluctuations or repeated points.
- Quantization must not collapse a meaningful hairpin into a zero-duration event.

## 5. Integration with the Existing Architecture

Integrate dynamics into the existing pipeline. Maintain clear separation between:

1. Raw automation extraction.
2. Timeline reconstruction.
3. Dynamics interpretation and normalization.
4. Notation representation.
5. MusicXML serialization.

Preserve original automation independently of interpreted dynamics. Do not modify note pitches, attacks, durations, voice assignments, staff assignments, rhythmic normalization, or existing metadata as a side effect. Keep notation normalization independent of dynamics interpretation.

Extend inspection functionality to expose raw automation, normalized curves, interpreted dynamics events, and diagnostics. Avoid implementing the production feature as a separate MusicXML patching script.

## 6. MusicXML Serialization

Use standard MusicXML direction elements:

- Discrete dynamics: `direction-type/dynamics`.
- Hairpins: `direction-type/wedge` with type `crescendo`, `diminuendo`, or `stop`.

Ensure that:

- Directions are positioned at the correct musical time within each measure.
- Direction offsets respect the corresponding measure's MusicXML divisions.
- Hairpins can span multiple measures.
- Every hairpin has a valid start and stop.
- Hairpins do not overlap unintentionally.
- Duplicate dynamics events are removed.
- Multi-staff instruments do not receive unnecessary duplicate markings on both staves.
- Staff placement is appropriate for the existing arrangement model.
- Dynamics remain editable in MuseScore Studio.

The legacy approach reportedly supported placing dynamics on staff 2 for grand-staff instruments. Verify this behavior and review whether it remains appropriate for the current exporter.

## 7. Regression and Acceptance Testing

Add synthetic unit tests covering:

- Constant volume.
- Abrupt increases and decreases.
- Linear crescendo and diminuendo.
- Multi-point gradual transitions.
- Insignificant fluctuations.
- Consecutive identical dynamics levels.
- Transitions shorter than the minimum hairpin duration.
- Hairpins crossing measure boundaries.
- Automation changes during sustained notes and silent passages.
- Cropping into an existing automation curve.
- Multiple independent instrument tracks.
- Grand-staff instruments.
- Projects without volume automation.

Use existing GarageBand projects and previously accepted dynamics-enhanced MusicXML scores as regression fixtures where available. Include the five-key-signature project as an integration regression case to ensure dynamics processing does not interfere with existing metadata or timeline events.

### Acceptance Criteria

- Exported MusicXML opens correctly in MuseScore Studio.
- Dynamics and hairpins are musically meaningful and visually readable.
- No unintended notes are introduced, removed, or modified.
- Existing tempo, meter, key signatures, percussion parts, and staff arrangements remain intact.
- No orphaned or zero-duration hairpins are generated.
- Projects without automation retain their existing musical output.
- Existing MVP regression tests continue to pass.

## 8. Scope Boundaries

This phase is limited to volume automation extraction and dynamics engraving.

Out of scope:

- Audio transcription.
- Dynamics inference from audio waveforms.
- Expression inference using LLMs.
- Pan, reverb, EQ, or other effect automation engraving.
- Changes to existing rhythmic normalization algorithms.
- Exact reproduction of continuous automation playback through discrete notation.
- GUI development.

Prioritize correctness, musical readability, maintainability, and compatibility with the completed MVP. Do not introduce unrelated refactoring.

The final goal is a score that a musician would reasonably want to read and perform, rather than a literal representation of every underlying automation event.
