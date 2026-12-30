"use client";

import { useState } from "react";
import { ArrowRight, CheckCircle2, FileMusic, FolderOpen, LockKeyhole, Music2, Power } from "lucide-react";
import { projectFiles } from "./drop";

type Selection = { project: string; source: string; destination: string; output: string };
type Job = { id: string; state: "running" | "complete" | "failed"; stdout: string; stderr: string };

async function request<T>(path: string, body?: FormData | string): Promise<T> {
  const response = await fetch("/api/" + path, {
    method: path.startsWith("jobs/") ? "GET" : "POST",
    headers: {
      Authorization: "Bearer " + location.hash.slice(1),
      ...(typeof body === "string" && { "Content-Type": "application/json" }),
    },
    body,
  });
  if (!response.ok) {
    const error = await response.json().catch(() => null);
    throw new Error(typeof error?.detail === "string" ? error.detail : "Operation failed. Please retry.");
  }
  return response.json();
}

/** Select one local project and track its conversion without blocking the page. */
export default function Converter() {
  const [selection, setSelection] = useState<Selection>();
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [result, setResult] = useState<Job>();
  const [drag, setDrag] = useState(false);
  const [closed, setClosed] = useState(false);

  async function run(label: string, action: () => Promise<void>) {
    if (busy) return;
    setBusy(label);
    setError("");
    try {
      await action();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Unable to complete the operation.");
    } finally {
      setBusy("");
    }
  }

  async function choose(path: string, files?: Promise<FormData>) {
    const next = await request<Selection | null>(path, await files);
    if (next) {
      setSelection(next);
      setResult(undefined);
    }
  }

  async function convert() {
    if (!selection) return;
    setResult(undefined);
    const { project, destination } = selection;
    let job = await request<Job>("jobs", JSON.stringify({ project, destination }));
    while (job.state === "running") {
      await new Promise(resolve => setTimeout(resolve, 400));
      job = await request<Job>("jobs/" + job.id);
    }
    if (job.state === "failed") throw new Error(job.stderr || "Conversion failed.");
    setResult(job);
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
    <div role="status">
      {error ? <pre>{error}</pre> : result && <>
        <p className="done"><CheckCircle2 size={17}/>MusicXML saved</p>
        {result.stderr && <details><summary>Conversion details</summary><pre>{result.stderr}</pre></details>}
      </>}
    </div>
    <button className="convert" disabled={!selection || !!busy} onClick={() => run("Converting…", convert)}>
      {busy || "Convert to MusicXML"} {!busy && <ArrowRight size={18}/>}
    </button>
    <footer><LockKeyhole size={14}/> Processed locally · No internet required</footer>
  </main>;
}
