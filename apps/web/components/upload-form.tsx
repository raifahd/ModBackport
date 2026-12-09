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
  const [compile, setCompile] = useState(false);
  const [project, setProject] = useState("");
  const [consent, setConsent] = useState(false);
  const [pending, setPending] = useState<"upload" | "lookup">();
  const [error, setError] = useState("");
  const [lookup, setLookup] = useState<Lookup>();
  const automaticBackport = sourceAnalysisEnabled && sourceBuildEnabled && sourceRecoveryEnabled;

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
    const submitter = (event.nativeEvent as SubmitEvent).submitter;
    const recover = submitter?.getAttribute("value") === "backport";
    payload.delete("upload-mode");
    payload.set("project", project.trim());
    if (!source) {
      payload.set("hash_consent", String(consent && !project.trim()));
      if (sourceRecoveryEnabled && recover) payload.set(automaticBackport ? "automatic_backport" : "recovery_approved", "true");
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
      setLookup(undefined);
      onCreate(job);
    } catch (failure) {
      setError(message(failure));
    } finally {
      setPending(undefined);
    }
  }

  return <section className="panel">
    <h2>{source ? "Analyze source" : "Upload a mod JAR"}</h2>
    <p className="muted">Your upload and report are private.</p>
    <form className="form" onSubmit={submit}>
      {sourceAnalysisEnabled && <fieldset className="stack" disabled={!!pending}>
        <legend>Upload type</legend>
        <label className="check"><input type="radio" name="upload-mode" checked={!source} onChange={() => { setSource(false); setReviewed(false); setError(""); }} />Use a built mod</label>
        <label className="check"><input type="radio" name="upload-mode" checked={source} onChange={() => { setSource(true); setError(""); }} />Analyze Java source</label>
      </fieldset>}
      <label className="field">{source ? "Java source ZIP" : "Mod JAR"}
        <input key={String(source)} onChange={() => setReviewed(false)} name="jar" type="file" accept={source ? ".zip,application/zip" : ".jar,application/java-archive"} required aria-describedby="upload-help" />
      </label>
      <p className="muted" id="upload-help">{source ? "Up to 32 MiB. We read Java source without running it." : "Up to 32 MiB."}</p>
      <label className="field">Modrinth project <span className="muted">Optional</span>
        <input name="project" placeholder="Project ID or slug" pattern="[A-Za-z0-9_\x2d]{1,64}" maxLength={64} value={project} onChange={(event) => { setProject(event.target.value); setLookup(undefined); setReviewed(false); }} />
      </label>
      <div><Button type="button" variant="secondary" disabled={!project.trim() || !!pending} onClick={checkProject}>{pending === "lookup" ? "Checking…" : "Check releases"}</Button></div>
      {lookup && <p role="status" className="muted">{lookup.title && `${lookup.title} · `}{lookup.status === "found" ? `${lookup.versions.length} target versions found` : lookup.status === "not_found_on_modrinth" ? "No Forge 1.17.1 version listed" : "Project could not be identified"}</p>}
      {source && <p className="muted">Only the project ID or slug is sent to Modrinth.</p>}
      {!source && !project.trim() && <label className="check"><input type="checkbox" checked={consent} onChange={(event) => setConsent(event.target.checked)} />Allow Modrinth to identify my upload by its SHA-512 hash.</label>}
      {!source && sourceRecoveryEnabled && <p className="muted">{automaticBackport ? "Start a backport to recover source, apply supported changes, and build a Forge 1.17.1 candidate from your JAR." : "Recover a private source ZIP from your JAR."} If Modrinth lists a target release for the identified mod, you’ll see that release first.</p>}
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
          I reviewed this ZIP, included the required licence notices, and checked that the publisher offers no Forge 1.17.1 release.
        </label>
        <p className="muted">If you enter a Modrinth project, we also check it before building. A passing build still needs a game test.</p>
      </fieldset>}
      {error && <p role="alert" className="alert">{error}</p>}
      {!source && sourceRecoveryEnabled ? <div className="actions">
        <Button type="submit" value="backport" disabled={!!pending}>{pending === "upload" ? "Uploading…" : automaticBackport ? "Start backport" : "Recover source"}</Button>
        <Button type="submit" variant="secondary" disabled={!!pending}>Start inspection</Button>
      </div> : <div><Button disabled={!!pending}>{pending === "upload" ? "Uploading…" : reviewed ? "Build candidate" : source ? "Analyze source" : "Start inspection"}</Button></div>}
    </form>
  </section>;
}
