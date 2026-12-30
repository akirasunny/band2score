import { visit } from "jsonc-parser";

export const fields = [
  {
    key: "metadata", title: "Tempo, meter and key", empty: "[]", stage: "build_timeline",
    help: 'Use original ticks for tempo and meter. Keys also accept measure positions such as "87.5" for halfway through bar 87.',
    example: `[
  {"kind": "meter", "tick": 0, "beats": 4, "beat_type": 4},
  {"kind": "key", "measure": "2.5", "tonic": "D", "mode": "minor"}
]`,
  },
  {
    key: "staff", title: "Staff layouts", empty: "{}", stage: "arrange",
    help: "Map exact track names from inspect --arranged to treble, bass or grand. Other tracks keep their inferred layouts.",
    example: `{
  "Piano": "grand",
  "Cello": "bass"
}`,
  },
  {
    key: "kit", title: "Drummer kit map", empty: "{}", stage: "percussion",
    help: "Map Drummer track names and MIDI numbers to printed instruments. The original MIDI numbers are preserved.",
    example: `{
  "Drummer": {
    "33": {"name": "Custom hit", "step": "F", "octave": 4, "notehead": "x"}
  }
}`,
  },
] as const;

export type Field = typeof fields[number];
export type Draft = { text: string; filename?: string; importError?: string };
export type Drafts = Record<Field["key"], Draft>;

/** Build fresh editor values when the source project changes. */
export function emptyDrafts(): Drafts {
  return Object.fromEntries(fields.map(f => [f.key, { text: f.empty }])) as Drafts;
}

function validate(field: Field, draft: Draft): { error?: string; active?: boolean } {
  if (draft.importError) return { error: draft.importError };
  if (!draft.text.trim()) return {};
  let parsed: unknown;
  try {
    parsed = JSON.parse(draft.text);
  } catch {
    // Native SyntaxError messages do not consistently report positions across browsers.
    let location = "";
    try {
      visit(draft.text, {
        onError: (_, _offset, _length, line, column) => {
          if (!location) location = ` at line ${line + 1}, column ${column + 1}`;
        },
      }, { disallowComments: true });
    } catch {
      return { error: "JSON is nested too deeply." };
    }
    return { error: `Invalid JSON${location}.` };
  }
  if (field.key === "metadata") {
    if (!Array.isArray(parsed)) return { error: "Expected a JSON array [ ]." };
    return { active: parsed.length > 0 };
  }
  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed))
    return { error: "Expected a JSON object { }." };
  return { active: Object.keys(parsed).length > 0 };
}

/** Keep only active original strings in the request, including their decimal digits. */
export function configurations(drafts: Drafts, drums: boolean) {
  const configs: Partial<Record<Field["key"], string>> = {};
  const errors: Partial<Record<Field["key"], string>> = {};
  for (const field of fields) {
    const key = field.key;
    if (key === "kit" && !drums) continue;
    const { error, active } = validate(field, drafts[key]);
    if (error) errors[key] = error;
    if (active) configs[key] = drafts[key].text;
  }
  return { configs, errors };
}
