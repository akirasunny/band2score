# Phase 5 single-voice notation

The optional notation JSON view consumes the Phase 4 normalized rhythm model. Tracks are still identified by candidate name. Each written note retains the normalized pitch and an occurrence reference (region, sequence and note offsets plus iteration) scoped to the project hash. Each symbol occupies an exact half-open interval on the current project clock. Written type, dots and the optional 3:2 ratio determine the same interval independently. Whole-measure rests take their duration from the meter.

## Spelling rules

- Build measures from the effective meter at tick zero and subsequent barline meter changes. Use denominator beats for simple meter and dotted beats for compound meters with numerators divisible by three above three. A 6/8 bar has two dotted-quarter beats. An off-bar meter change requires further boundary evidence. Round the last displayed measure up to a complete bar using the pitched-region and event extent.
- Split a sustain at a barline. Within a measure, choose the fewest legal conventional values from whole through 64th with up to two dots, then prefer fewer dots. An off-beat fragment ordinarily ends at the next beat. Simple-meter half-beat syncopations can span a beat when they preserve the midpoint of a four-beat bar. Tie only contiguous fragments of one source occurrence. Adjacent same-pitch attacks keep separate identities.
- Fill empty measures with a full-measure rest. For partial silence, combine complete beats into aligned rest groups. Beams join adjacent short notes within the same beat and tuplet group. Secondary beams and hooks reflect the written subdivision. Rests and unresolved spans interrupt beams.
- Keep Phase 4 triplet windows. Spell using written duration times two thirds, including gaps within the group, and label the group's first and last symbols. Any genuinely overlapping cluster occupies an unresolved span and lists every input event in diagnostics. Defer a tuplet if an unresolved overlap breaks its group. Unspellable intervals retain their exact tick span. An incomplete sustain never emits dangling ties.
- Repeat the measure filter to inspect selected bars. Numbers refer to the cropped timeline if applicable. The full notation is computed before selecting bars, so a tie at a displayed boundary can legitimately connect to an adjacent undisplayed bar.

## 無可奈何 passage checks

The pitched fixture contains 1,595 normalized occurrences. The single-voice model spells 692; 903 are in 282 overlapping clusters awaiting chord and voice assignment. The integration test reconstructs every supported occurrence from the symbol stream and compares onset, end and pitch. It accounts separately for every deferred occurrence and validates the duration of every written symbol and every measure.

| Passage | Model result |
|---|---|
| Flute mm.17–18 | The second half of m.17 ties across the barline to one whole note in m.18. The barline accounts for that tie. |
| Flute m.19 | The legacy reference has six tie starts. The new spelling has one: the sustain starting on the final sixteenth of beat one continues as a dotted half. |
| Melody mm.18, 20–21 | In m.18 the legacy reference has three tie starts; the new spelling has one. The two same-pitch fragments of the sustained event share its ID. A sustain crossing from m.20 into m.21 keeps its barline tie. Melody m.17 contains an overlap and remains partly deferred. |
| Melody and Strings mm.81–82 | Melody m.81 beams its eighths by beat. In m.82 the opening sixteenths share two beams; the syncopated sustain uses a dotted quarter tied to a sixteenth at the midpoint. Strings m.81 has two pairs of eighths and one half; m.82 has two half notes. Piano and Guzheng each have four unresolved clusters in each of these bars. |
| Arpeggios mm.67–75 and 85 | Each three-note group has written sixteenths, a 3:2 ratio, start/stop markers and two beam levels. M.75 retains its three-note opening and fills the remaining time with rests. |

These checks establish exact timing and symbol structure. Visual readability in MuseScore awaits the exporter and musician review. Percussion, chords, voice assignment and staff arrangement remain with their planned phases.
