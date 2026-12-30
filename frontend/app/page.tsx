"use client";

import { useState } from "react";
import { ArrowRight, CheckCircle2, FileMusic, FolderOpen, LockKeyhole, Music2, Power, Settings2 } from "lucide-react";
import { projectFiles } from "./drop";
import { configurations, emptyDrafts, fields } from "./config";
import { Editor } from "./editor";

type Selection = { project: string; source: string; destination: string; output: string };
type Job = {
  id: string;
  state: "running" | "complete" | "failed";
  stdout: string;
  stderr: string;
  report?: { message: string; stage: string };
  suggestion?: Selection;
};

const defaults = {
  start: "beginning", measure: "1", drums: true, dynamics: true, grid: "1/16", skipUnavailable: false,
};

class DestinationConflict extends Error {
  constructor(readonly suggestion: Selection) {
    super("This file already exists.");
  }
}

function recovery(job: Job) {
  const message = job.report?.message ?? job.stderr;
  if (message.includes("Cannot infer empty measures"))
    return "Playback is unresolved. Choose Specific measure and enter the first original measure to keep.";
  if (/missing_cached_hits|missing_region_timing|unsupported_percussion_playback_flag/.test(message))
    return "A Drummer track is unavailable. Check its cache or explicitly skip unavailable tracks in Advanced settings.";
  return message || "Conversion failed.";
}

async function request<T>(path: string, body?: FormData | string, method = "POST"): Promise<T> {
  const response = await fetch("/api/" + path, {
    method,
    headers: {
      Authorization: "Bearer " + location.hash.slice(1),
      ...(typeof body === "string" && { "Content-Type": "application/json" }),
    },
    body,
  });
  if (!response.ok) {
    const error = await response.json().catch(() => null);
    if (response.status === 409 && path === "jobs" && error?.suggestion)
      throw new DestinationConflict(error.suggestion);
    throw new Error(typeof error?.detail === "string" ? error.detail : "Operation failed. Please retry.");
  }
  return response.json();
}

/** Select one local project and track its conversion without blocking the page. */
export default function Converter() {
  const [selection, setSelection] = useState<Selection>();
  const [options, setOptions] = useState(defaults);
  const [drafts, setDrafts] = useState(emptyDrafts);
  const { configs, errors } = configurations(drafts, options.drums);
  const active = fields.filter(field => configs[field.key]);
  const invalidConfig = Object.keys(errors).length > 0;
  const measure = Number(options.measure);
  const invalid = options.start === "measure" && (!Number.isSafeInteger(measure) || measure < 1);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [result, setResult] = useState<Job>();
  const [suggestion, setSuggestion] = useState<Selection>();
  const [drag, setDrag] = useState(false);
  const [closed, setClosed] = useState(false);

  async function run(label: string, action: () => Promise<void>) {
    if (busy) return;
    const trigger = document.activeElement;
    setBusy(label);
    setError("");
    try {
      await action();
    } catch (e) {
      if (e instanceof DestinationConflict) setSuggestion(e.suggestion);
      else setError(e instanceof Error ? e.message : "Unable to complete the operation.");
    } finally {
      setBusy("");
      // Disabling a button during a dialog or conversion can lose the keyboard position.
      requestAnimationFrame(() => {
        if (document.activeElement === document.body && trigger instanceof HTMLButtonElement) {
          if (trigger.disabled) document.querySelector<HTMLButtonElement>(".collision button")?.focus();
          else trigger.focus({ preventScroll: true });
        }
      });
    }
  }

  async function choose(path: string, files?: Promise<FormData>) {
    const next = await request<Selection | null>(path, await files);
    if (next) {
      if (path !== "destination" && selection) {
        setOptions(defaults);
        setDrafts(emptyDrafts());
      }
      setSelection(next);
      setSuggestion(undefined);
      setResult(undefined);
    }
  }

  async function convert() {
    if (!selection) return;
    setResult(undefined);
    const { project, destination } = selection;
    const { start, drums, dynamics, grid, skipUnavailable } = options;
    let job = await request<Job>("jobs", JSON.stringify({
      project, destination,
      options: { start: start === "measure" ? measure : start, drums, dynamics, grid, skipUnavailable, configs },
    }));
    while (job.state === "running") {
      await new Promise(resolve => setTimeout(resolve, 400));
      job = await request<Job>("jobs/" + job.id, undefined, "GET");
    }
    setResult(job);
    setSuggestion(job.suggestion);
  }

  if (closed) return <main>band2score has quit. You can close this tab.</main>;

  return <main onDragOver={e => e.preventDefault()} onDrop={e => e.preventDefault()}>
    <header>
      <span className="logo"><Music2 size={25} /></span>
      <div><h1>band2score</h1><p>GarageBand to MusicXML</p></div>
      <button className="quit" disabled={!!busy} onClick={() => run("Closing…", async () => {
        await request("quit"); setClosed(true);
      })}><Power size={15}/> Quit</button>
    </header>
    <section className={drag ? "drop active" : "drop"}
      onDragOver={e => { e.preventDefault(); setDrag(!busy); }}
      onDragLeave={() => setDrag(false)}
      onDrop={e => {
        e.preventDefault();
        setDrag(false);
        if (!busy) void run("Reading project…", () => choose("drop", projectFiles(e.dataTransfer.items)));
      }}>
      <FileMusic size={42} strokeWidth={1.65} />
      <h2>{selection ? selection.source.split("/").pop() : "Drop a GarageBand project here"}</h2>
      <p>{selection?.source.includes("/") ? selection.source : ".band or .band.zip"}</p>
      <button disabled={!!busy} onClick={() => run("Choosing project…", () => choose("browse"))}>
        <FolderOpen size={17}/>{selection ? "Change project…" : "Browse…"}
      </button>
    </section>
    <div className="output">
      <div><strong>Save MusicXML to</strong><p>{selection?.output || "Select a project to choose a destination"}</p></div>
      <button disabled={!selection || !!busy} onClick={() => run("Choosing destination…", () => choose("destination"))}>Change…</button>
    </div>
    <fieldset disabled={!!busy}>
      <legend>Conversion settings</legend>
      <label className="row">Start at
        <select value={options.start} onChange={e => setOptions({...options, start: e.target.value})}>
          <option value="beginning">Beginning of project</option>
          <option value="auto">First occupied measure</option>
          <option value="measure">Specific measure</option>
        </select>
      </label>
      {options.start === "measure" && <>
        <label className="row">Original measure
          <input type="number" min="1" step="1" required aria-invalid={invalid}
            value={options.measure} onChange={e => setOptions({...options, measure: e.target.value})}/>
        </label>
        {invalid && <p role="alert">Enter a whole measure number starting at 1.</p>}
      </>}
      <label><input type="checkbox" checked={options.drums}
        onChange={e => setOptions({...options, drums: e.target.checked, skipUnavailable: false})}/>
        Include Drummer tracks</label>
      <label><input type="checkbox" checked={options.dynamics}
        onChange={e => setOptions({...options, dynamics: e.target.checked})}/>
        Export dynamics and hairpins</label>
      <details className="advanced">
        <summary><Settings2 size={17}/> Advanced settings
          {invalidConfig ? <span className="issue">Check JSON</span> :
            active.length > 0 && <span className="active">{active.length} active</span>}
        </summary>
        <label className="row">Rhythm grid
          <select value={options.grid} onChange={e => setOptions({...options, grid: e.target.value})}>
            {["1/8", "1/16", "1/32"].map(grid => <option key={grid}>{grid}</option>)}
          </select>
        </label>
        <p>Applies to pitched rhythms. Triplets are detected automatically.</p>
        <label><input type="checkbox" disabled={!options.drums} checked={options.skipUnavailable}
          onChange={e => setOptions({...options, skipUnavailable: e.target.checked})}/>
          Skip unavailable Drummer tracks</label>
        <p>One unusable region can exclude the entire track.</p>
        <h3>JSON overrides</h3>
        {fields.map(field => <Editor key={field.key} field={field} draft={drafts[field.key]}
          active={!!configs[field.key]} disabled={field.key === "kit" && !options.drums}
          error={errors[field.key] || (configs[field.key] && result?.report?.stage === field.stage
            ? result.report.message : undefined)}
          change={draft => {
            setDrafts(previous => ({...previous, [field.key]: draft}));
            setResult(undefined);
          }}
          read={action => run("Reading JSON…", action)}/>)}
      </details>
      {active.length > 0 && <p className="applied">Applying {active.map(f => f.title).join(" · ")}</p>}
      {!options.drums && !/^\s*(?:\{\s*\})?\s*$/.test(drafts.kit.text) &&
        <p className="applied">Drummer kit map ignored</p>}
    </fieldset>
    <div role="status">
      {busy === "Converting…" && <progress aria-label="Converting project"/>}
      {error && <pre>{error}</pre>}
      {suggestion && <div className="collision">
        <p>This file already exists. Use a new name or change the destination.</p>
        <button disabled={!!busy} onClick={() => {
          setSelection(suggestion); setSuggestion(undefined); setResult(undefined); setError("");
        }}>Use {suggestion.output.split("/").pop()}</button>
      </div>}
      {result?.state === "complete" && <div className="success">
        <span className="done"><CheckCircle2 size={17}/>MusicXML saved</span>
        <button disabled={!!busy} onClick={() => run("Revealing…", async () => {
          await request("jobs/" + result.id + "/reveal");
        })}>Reveal in Finder</button>
      </div>}
      {result?.state === "failed" && !result.suggestion && <p role="alert">{recovery(result)}</p>}
      {result?.report && <details><summary>Show report</summary>
        <pre>{JSON.stringify(result.report, null, 2)}</pre></details>}
      {(result?.stderr || (result?.state === "failed" && result.stdout)) &&
        <details><summary>Conversion details</summary><pre>{result.stderr}{result.stdout}</pre></details>}
    </div>
    <button className="convert" disabled={!selection || !!busy || invalid || invalidConfig || !!suggestion}
      onClick={() => run("Converting…", convert)}>
      {busy || "Convert to MusicXML"} {!busy && <ArrowRight size={18}/>}
    </button>
    <footer><LockKeyhole size={14}/> Processed locally · No internet required</footer>
  </main>;
}
