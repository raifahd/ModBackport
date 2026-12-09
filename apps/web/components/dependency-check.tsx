"use client";

import { useState, type FormEvent } from "react";
import { api, message, type DependencyLookup, type SourceReport } from "@/lib/api";
import { ReleaseCheck } from "./release-check";
import { Button } from "./ui/button";

export function DependencyCheck({ jobId, dependencies }: { jobId: string; dependencies: SourceReport["forge_dependencies"] }) {
  const [modId, setModId] = useState(dependencies[0].mod_id);
  const [project, setProject] = useState("");
  const [result, setResult] = useState<DependencyLookup>();
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);
  const dependency = dependencies.find((item) => item.mod_id === modId);

  async function check(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setPending(true);
    setResult(undefined);
    setError("");
    try {
      const query = new URLSearchParams({ project: project.trim() });
      setResult(await api<DependencyLookup>(`/inspections/${jobId}/dependencies/${encodeURIComponent(modId)}?${query}`));
    } catch (failure) {
      setError(message(failure));
    } finally {
      setPending(false);
    }
  }

  return <section className="stack">
    <h3>Check required Forge mods</h3>
    <form className="form" onSubmit={check}>
      <label className="field">Required mod ID
        <select value={modId} disabled={pending} onChange={(event) => {
          setModId(event.target.value);
          setProject("");
          setResult(undefined);
          setError("");
        }}>
          {dependencies.map((item) => <option key={item.mod_id} value={item.mod_id}>{item.mod_id}</option>)}
        </select>
      </label>
      <p className="muted">Declared ranges {dependency?.ranges.map((range) => range || "unspecified").join(" and ")}</p>
      <label className="field">Dependency’s Modrinth project
        <input value={project} pattern="[A-Za-z0-9_\x2d]{1,64}" maxLength={64} placeholder="Project ID or slug"
          required disabled={pending} onChange={(event) => {
            setProject(event.target.value);
            setResult(undefined);
            setError("");
          }} />
      </label>
      <div><Button variant="secondary" disabled={pending || !project.trim()}>
        {pending ? "Checking…" : "Check dependency releases"}
      </Button></div>
      {error && <p className="alert" role="alert">{error}</p>}
    </form>
    {result && <div className="stack">
      <ReleaseCheck lookup={result.release} rangeMatches={result.range_matches} />
      {result.release.status === "found" && <p className="muted">Confirm the mod ID and version inside the JAR before using it.</p>}
    </div>}
  </section>;
}
