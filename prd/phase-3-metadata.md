# Phase 3 metadata and cropping

## Source evidence

The 無可奈何 project contains three candidate tempo sequences. At sequence 20703 all nine tempo markers have flag 01. The lanes at 21708 and 22713 have flag 01 on their opening marker and 81 on their eight later markers. The second lane shifts later positions, and the third duplicates the first lane's positions. The inspector selects the unique lane made entirely of 01 markers. It reports ambiguity or malformed sequences and keeps the successfully inspected candidate lanes in raw JSON. This selection rule has been verified on one source package.

Within the Phase 1 sequence window, a 16-byte slot beginning with 60 00 00 00 carries its source tick at +4 and flag at +15. The following slot begins with little-endian BPM in ten-thousandths. Subtracting the candidate source origin gives the project tick. Report BPM as a JSON integer rounded to the nearest whole BPM, with half BPM rounded up. Preserve the source integer in raw_bpm_ten_thousandths. The nine raw tick/BPM pairs match the accepted XML. The source value 671649 at tick 284400 yields 67 BPM, and 430000 at tick 326080 yields 43 BPM. Repeated 68 BPM marks at distinct positions remain separate. Source events carry sequence and record byte offsets.

The selected alternative's sibling MetaData.plist has SongSignatureNumerator=4, SongSignatureDenominator=4, SongKey=F and SongGenderKey=major. Use those summary values as opening candidates and mark their source and package-relative path. The file also reports BeatsPerMinute=52; the tempo sequence provides the position-specific evidence. The reference score uses a one-flat minor signature supplied by the legacy writer's explicit override. The inspector preserves F major from the package. An explicit override can reproduce D minor. The named plist fields give key and meter provenance; they do not establish changes later in a piece. Absent metadata is reported.

## Timeline behavior

Metadata overrides use absolute, original project ticks. A single override replaces the event of the same type at that tick and the displaced event is logged. Duplicate overrides of the same kind and tick are rejected. Effective events are ordered by tick, then kind. Override BPM follows the same whole-number rounding rule. Mid-measure positions retain their exact ticks.

Explicit crop uses the effective meter map, beginning at original measure 1, tick zero. Meter changes on a barline change that bar's length. Crossing an off-bar meter change with ambiguous measure numbering, or requesting a boundary with insufficient timing evidence, produces an error. Automatic crop removes complete empty measures before the earliest supported attack. It retains a partially occupied opening bar. Unresolved records or tracks prevent a claim that the intro is empty. An empty timeline is left at measure 1. Identification of a separately numbered anacrusis needs additional source evidence.

At the cut, sustain tails survive with onset zero. Omitted notes and clipped sustains have diagnostic entries. Region starts shift onto the new clock and can be negative for a region beginning before the cut. Raw source ticks and file offsets retain their original meaning. Tempo, key and meter each carry their last effective event to tick zero; an event exactly at the cut supersedes earlier events of its kind. The crop records the original start measure and tick, and surviving metadata retains its original tick.

## Acceptance limits

Directory and ZIP timelines use the same selected binary and sibling plist. The existing Phase 2 multiset comparison still covers uncropped notes. Tests cover all nine 無可奈何 tempo positions, override precedence, multiple parts, a six-measure crop spanning a meter change, sustained notes at the cut and ambiguous auto-crop. In the 三夢記 reference the cropped opening tempo is 76 BPM. In 名二子說 the first part changes key 1920 ticks into measures 87 and 88 (960 divisions per quarter). These are score-side checkpoints; source verification of the crop and in-song key and meter decoding still needs the original projects.
