import { useEffect, useRef } from "react";
import type { Draft, Field } from "./config";

type Props = {
  field: Field;
  draft: Draft;
  active: boolean;
  disabled: boolean;
  error?: string;
  change: (draft: Draft) => void;
  read: (action: () => Promise<void>) => void;
};

/** Edit a local copy of a configuration without writing to the imported file. */
export function Editor({ field, draft, active, disabled, error, change, read }: Props) {
  const input = useRef<HTMLInputElement>(null);
  const details = useRef<HTMLDetailsElement>(null);
  const label = field.title + " JSON";

  useEffect(() => {
    if (error && details.current) {
      details.current.open = true;
      const parent = details.current.parentElement?.closest("details");
      if (parent) parent.open = true;
    }
  }, [error]);

  async function load(file: File) {
    try {
      const text = new TextDecoder("utf-8", { fatal: true }).decode(await file.arrayBuffer());
      change({ text, filename: file.name });
    } catch {
      change({ ...draft, importError: `Could not read ${file.name} as UTF-8. Choose another file, edit or reset.` });
    }
  }

  return <details className="editor" ref={details}>
    <summary>{field.title}
      <span className={error ? "issue" : active ? "active" : ""}>
        {disabled ? "Drummer off" : error ? "Check JSON" : active ? "Active" : "Optional"}
      </span>
    </summary>
    {disabled ? <p>Enable Drummer tracks to use this map. Its contents are ignored.</p> : <>
      <p>{field.help}</p>
      <div className="tools">
        <input type="file" ref={input} hidden accept=".json,application/json" aria-label={label + " file"}
          onChange={e => {
            const file = e.target.files?.[0];
            e.target.value = "";
            if (file) read(() => load(file));
          }}/>
        <button onClick={() => input.current?.click()}>Choose…</button>
        <button onClick={() => change({ text: field.empty })}>Reset</button>
        {draft.filename && <small>Imported from {draft.filename}</small>}
      </div>
      <textarea value={draft.text} aria-label={label} rows={5} spellCheck={false}
        aria-invalid={!!error} aria-describedby={error ? field.key + "-error" : undefined}
        onChange={e => change({ text: e.target.value, filename: draft.filename })}/>
      {error && <p id={field.key + "-error"} role="alert">{error}</p>}
      <details className="example"><summary>Show example</summary><pre>{field.example}</pre></details>
    </>}
  </details>;
}
