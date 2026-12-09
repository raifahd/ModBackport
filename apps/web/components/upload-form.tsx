"use client";

import { useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { api, message, type JobCreated, type Lookup } from "@/lib/api";

export function UploadForm({ onCreate, sourceAnalysisEnabled, sourceCompileEnabled, sourceBuildEnabled, sourceRecoveryEnabled }: {
  onCreate: (job: JobCreated) => void;
  sourceAnalysisEnabled: boolean;
  sourceCompileEnabled: boolean;
  sourceBuildEnabled: boolean;
  sourceRecoveryEnabled: boolean;
}) {
  const [source, setSource] = useState(false);
  const [reviewed, setReviewed] = useState(false);
  const [recover, setRecover] = useState(false);
  const [compile, setCompile] = useState(false);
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
    payload.delete("upload-mode");
    payload.set("project", project.trim());
    if (!source) {
      payload.set("hash_consent", String(consent && !project.trim()));
      if (sourceRecoveryEnabled && recover) payload.set("recovery_approved", "true");
    }
    if (source && sourceBuildEnabled && reviewed) payload.set("build_reviewed", "true");
    else if (source && sourceCompileEnabled && compile) payload.set("compile_check", "true");
    setPending("upload");
    setError("");
    try {
      const job = await api<JobCreated>("/inspections", { method: "POST", body: payload });
      form.reset();
      setProject("");
      setConsent(false);
      setCompile(false);
      setReviewed(false);
      setRecover(false);
      setLookup(undefined);
      onCreate(job);
    } catch (failure) {
      setError(message(failure));
    } finally {
      setPending(undefined);
    }
  }

  return <section className="panel">
    <h2>{source ? "Analyze source" : "Inspect a JAR"}</h2>
    <p className="muted">Your upload and report are private.</p>
    <form className="form" onSubmit={submit}>
      {sourceAnalysisEnabled && <fieldset className="stack" disabled={!!pending}>
        <legend>Upload type</legend>
        <label className="check"><input type="radio" name="upload-mode" checked={!source} onChange={() => { setSource(false); setReviewed(false); setError(""); }} />Inspect a built mod</label>
        <label className="check"><input type="radio" name="upload-mode" checked={source} onChange={() => { setSource(true); setRecover(false); setError(""); }} />Analyze Java source</label>
      </fieldset>}
      <label className="field">{source ? "Java source ZIP" : "Mod JAR"}
        <input key={String(source)} onChange={() => { setReviewed(false); setRecover(false); }} name="jar" type="file" accept={source ? ".zip,application/zip" : ".jar,application/java-archive"} required aria-describedby="upload-help" />
      </label>
      <p className="muted" id="upload-help">{source ? "Up to 32 MiB. Upload Java source you’re authorized to submit. We read the code without running it." : "Up to 32 MiB. Inspection reads metadata and class headers."}</p>
      <label className="field">Modrinth project <span className="muted">Optional</span>
        <input name="project" placeholder="Project ID or slug" pattern="[A-Za-z0-9_\x2d]{1,64}" maxLength={64} value={project} onChange={(event) => { setProject(event.target.value); setLookup(undefined); setReviewed(false); setRecover(false); }} />
      </label>
      <div><Button type="button" variant="secondary" disabled={!project.trim() || !!pending} onClick={checkProject}>{pending === "lookup" ? "Checking…" : "Check releases"}</Button></div>
      {lookup && <p role="status" className="muted">{lookup.title && `${lookup.title} · `}{lookup.status === "found" ? `${lookup.versions.length} target versions found` : lookup.status === "not_found_on_modrinth" ? "No Forge 1.17.1 version listed" : "Project could not be identified"}</p>}
      {source && <p className="muted">Only the project ID or slug is sent to Modrinth.</p>}
      {!source && !project.trim() && <label className="check"><input type="checkbox" checked={consent} onChange={(event) => setConsent(event.target.checked)} />Allow Modrinth to identify my upload by its SHA-512 hash.</label>}
      {!source && sourceRecoveryEnabled && <fieldset className="stack" disabled={!!pending}>
        <legend>Recover source for a backport</legend>
        <label className="check">
          <input type="checkbox" checked={recover} onChange={(event) => setRecover(event.target.checked)} />
          I have permission to recover source from this JAR and checked for an official Forge 1.17.1 release.
        </label>
        <p className="muted">Get a private source ZIP to review and adapt for the target.</p>
      </fieldset>}
      {source && sourceCompileEnabled && <label className="check">
        <input type="checkbox" disabled={reviewed} checked={compile} onChange={(event) => setCompile(event.target.checked)} />
        Also check Java compilation against Forge 1.17.1.
      </label>}
      {source && sourceBuildEnabled && <fieldset className="stack" disabled={!!pending}>
        <legend>Build a candidate JAR</legend>
        <label className="check">
          <input type="checkbox" checked={reviewed} onChange={(event) => {
            setReviewed(event.target.checked);
            if (event.target.checked) setCompile(false);
          }} />
          I reviewed this ZIP, included the required licence notices, have permission to build and download it, and checked that the publisher offers no Forge 1.17.1 release.
        </label>
        <p className="muted">If you enter a Modrinth project, we also check it before building. A passing build still needs a game test.</p>
      </fieldset>}
      {error && <p role="alert" className="alert">{error}</p>}
      <div><Button disabled={!!pending}>{pending === "upload" ? "Uploading…" : reviewed ? "Build candidate" : source ? "Analyze source" : recover ? "Inspect and recover source" : "Start inspection"}</Button></div>
    </form>
  </section>;
}
