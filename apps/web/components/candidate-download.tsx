"use client";

import { useState, type FormEvent } from "react";
import { api, message, type Report } from "@/lib/api";
import { Button, buttonClass } from "./ui/button";

const changeLabels = {
  parse: "Replace ResourceLocation.parse",
  withDefaultNamespace: "Replace ResourceLocation.withDefaultNamespace",
  fromNamespaceAndPath: "Replace ResourceLocation.fromNamespaceAndPath",
  tryBuild: "Replace ResourceLocation.tryBuild for a valid literal ID",
  literal: "Create literal Minecraft text with TextComponent",
  translatable: "Create translated Minecraft text with TranslatableComponent",
  empty: "Create empty Minecraft text with TextComponent",
  registerKeyMappings: "Register key bindings during Forge client setup",
  targetJavaFml: "Set the JavaFML requirement to 37",
  targetMinecraft: "Set the Minecraft requirement to 1.17.1",
  targetForge: "Set the Forge requirement to 37.1.1",
};

export function AdaptationChanges({ jobId, adapted }: { jobId: string; adapted: NonNullable<Report["adapted_source"]> }) {
  return <>
    <details open><summary>{adapted.changes.length} supported {adapted.changes.length === 1 ? "change" : "changes"}</summary>
      <ul>{adapted.changes.map((change, index) => <li key={index}><code>{change.file}:{change.line}</code> · {changeLabels[change.method]}</li>)}</ul>
    </details>
    <div><a className={buttonClass()} href={`/api/v1/inspections/${jobId}/source/adapted`} download>Download adapted source ZIP</a></div>
  </>;
}

export function CandidateDownload<T extends Report>({ jobId, report, onReport }: { jobId: string; report: T; onReport: (result: T) => void }) {
  const [testStatus, setTestStatus] = useState(report.verification.game_test);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const { candidate, game_test_recorded_at: tested, verification } = report;
  if (!candidate || verification.build !== "passed") return null;

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!candidate) return;
    setSaving(true);
    setError("");
    try {
      onReport(await api<T>(`/inspections/${jobId}/game-test`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ status: testStatus, candidate_sha256: candidate.sha256 }),
      }));
    } catch (failure) {
      setError(message(failure));
    } finally {
      setSaving(false);
    }
  }

  return <>
    {tested && <p className="muted">Reported by you on {new Date(tested).toLocaleString()}.</p>}
    <div><a className={buttonClass()} href={`/api/v1/inspections/${jobId}/candidate`} download>Download candidate JAR</a></div>
    <form className="form" onSubmit={save}>
      <label className="field">Your Minecraft test result
        <select value={testStatus} disabled={saving} onChange={(event) => setTestStatus(event.target.value as typeof testStatus)}>
          <option value="not_run">Not run</option>
          <option value="passed">Passed</option>
          <option value="failed">Failed</option>
        </select>
      </label>
      <div><Button variant="secondary" disabled={saving || testStatus === verification.game_test}>{saving ? "Saving…" : "Save game test"}</Button></div>
      {error && <p className="alert" role="alert">{error}</p>}
    </form>
  </>;
}
