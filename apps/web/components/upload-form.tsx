"use client";

import { useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { api, message, type JobCreated, type Lookup } from "@/lib/api";

export function UploadForm({ onCreate }: { onCreate: (job: JobCreated) => void }) {
  const [project, setProject] = useState("");
  const [consent, setConsent] = useState(false);
  const [pending, setPending] = useState<"upload" | "lookup">();
  const [error, setError] = useState("");
  const [lookup, setLookup] = useState<Lookup>();

  async function checkProject() {
    setPending("lookup");
    setError("");
    setLookup(undefined);
    try {
      setLookup(await api<Lookup>(`/modrinth/projects/${encodeURIComponent(project.trim())}`));
    } catch (failure) {
      setError(message(failure));
    } finally {
      setPending(undefined);
    }
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const payload = new FormData(form);
    payload.set("project", project.trim());
    payload.set("hash_consent", String(consent && !project.trim()));
    setPending("upload");
    setError("");
    try {
      const job = await api<JobCreated>("/inspections", { method: "POST", body: payload });
      form.reset();
      setProject("");
      setConsent(false);
      setLookup(undefined);
      onCreate(job);
    } catch (failure) {
      setError(message(failure));
    } finally {
      setPending(undefined);
    }
  }

  return <section className="panel">
    <h2>Inspect a JAR</h2>
    <p className="muted">Your upload and report are private.</p>
    <form className="form" onSubmit={submit}>
      <label className="field">Mod JAR<input name="jar" type="file" accept=".jar,application/java-archive" required aria-describedby="jar-help" /></label>
      <p className="muted" id="jar-help">Up to 32 MiB. Inspection reads metadata and class headers.</p>
      <label className="field">Modrinth project <span className="muted">Optional</span>
        <input name="project" placeholder="Project ID or slug" pattern="[A-Za-z0-9_\x2d]{1,64}" maxLength={64} value={project} onChange={(event) => { setProject(event.target.value); setLookup(undefined); }} />
      </label>
      <div><Button type="button" variant="secondary" disabled={!project.trim() || !!pending} onClick={checkProject}>{pending === "lookup" ? "Checking…" : "Check releases"}</Button></div>
      {lookup && <p role="status" className="muted">{lookup.title && `${lookup.title} · `}{lookup.status === "found" ? `${lookup.versions.length} target versions found` : lookup.status === "not_found_on_modrinth" ? "No Forge 1.17.1 version listed" : "Project could not be identified"}</p>}
      {!project.trim() && <label className="check"><input type="checkbox" checked={consent} onChange={(event) => setConsent(event.target.checked)} />Allow Modrinth to identify my upload by its SHA-512 hash.</label>}
      {error && <p role="alert" className="alert">{error}</p>}
      <div><Button disabled={!!pending}>{pending === "upload" ? "Uploading JAR…" : "Start inspection"}</Button></div>
    </form>
  </section>;
}
