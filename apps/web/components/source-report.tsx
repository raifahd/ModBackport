"use client";

import { useState, type FormEvent } from "react";
import { api, message, type Job, type JobCreated, type SourceReport } from "@/lib/api";
import { codeText, nextSteps, projectText, readinessText, summarizeSource } from "@/lib/source-checklist";
import { DependencyCheck } from "./dependency-check";
import { CompareSource } from "./compare-source";
import { ReleaseCheck } from "./release-check";
import { Button, buttonClass } from "./ui/button";

function downloadChecklist(report: SourceReport) {
  const url = URL.createObjectURL(new Blob([summarizeSource(report)], { type: "text/plain;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = "modbackport-1.17.1-checklist.txt";
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

type Showing = SourceReport["source_analysis"]["findings"];

function Findings({ items, labels }: { items: Showing; labels: Record<string, string> }) {
  return <ul>{items.map((finding, index) => <li key={index}>
    <strong>{labels[finding.code] ?? finding.code.replaceAll("_", " ")}</strong>
    {finding.symbol && <> · {finding.symbol}</>}
    {finding.file && <><br /><code>{finding.file}{finding.code === "source_licence_file" ? "" : `:${finding.line}:${finding.column}`}</code></>}
  </li>)}</ul>;
}

export function SourceReportView({ jobId, report, comparisonOptions, onReport, onBuild, onAdapt }: {
  jobId: string;
  report: SourceReport;
  comparisonOptions: Job[];
  onReport: (report: SourceReport) => void;
  onBuild?: (job: JobCreated) => void;
  onAdapt?: (job: JobCreated) => void;
}) {
  const [testStatus, setTestStatus] = useState(report.verification.game_test);
  const [savingTest, setSavingTest] = useState(false);
  const [testError, setTestError] = useState("");
  const [reviewed, setReviewed] = useState(false);
  const [building, setBuilding] = useState(false);
  const [buildError, setBuildError] = useState("");
  const [adaptationApproved, setAdaptationApproved] = useState(false);
  const [adapting, setAdapting] = useState(false);
  const [adaptationError, setAdaptationError] = useState("");
  const adapted = report.adapted_source;

  async function requestAdaptation(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!onAdapt || !adaptationApproved || adapting) return;
    setAdapting(true);
    setAdaptationError("");
    try {
      onAdapt(await api<JobCreated>(`/inspections/${jobId}/source/adapt`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ reviewed: true, source_sha256: report.input_evidence.sha256 }),
      }));
    } catch (error) {
      setAdaptationError(message(error));
    } finally {
      setAdapting(false);
    }
  }

  async function requestBuild(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!onBuild || !reviewed || building) return;
    setBuilding(true);
    setBuildError("");
    try {
      onBuild(await api<JobCreated>(`/inspections/${jobId}/source/build`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ reviewed: true, source_sha256: adapted?.sha256 ?? report.input_evidence.sha256 }),
      }));
    } catch (error) {
      setBuildError(message(error));
    } finally {
      setBuilding(false);
    }
  }

  async function saveGameTest(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!report.candidate) return;
    setSavingTest(true);
    setTestError("");
    try {
      onReport(await api<SourceReport>(`/inspections/${jobId}/game-test`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ status: testStatus, candidate_sha256: report.candidate.sha256 }),
      }));
    } catch (error) {
      setTestError(message(error));
    } finally {
      setSavingTest(false);
    }
  }

  const analysis = report.source_analysis;
  const releaseAllowsWork = !report.official_release_lookup || report.official_release_lookup.status === "not_found_on_modrinth";
  const canRequestBuild = onBuild && !report.build_detail && report.verification.build === "not_run"
    && releaseAllowsWork;
  const canAdapt = onAdapt && !report.adaptation_detail && !report.build_detail && releaseAllowsWork;
  const readiness = analysis.findings.filter((finding) => Object.hasOwn(readinessText, finding.code));
  const projectDetails = analysis.findings.filter((finding) => Object.hasOwn(projectText, finding.code));
  const codeFindings = analysis.findings.filter((finding) =>
    !Object.hasOwn(readinessText, finding.code) && !Object.hasOwn(projectText, finding.code));
  return <article className="panel stack report">
    <div><p className="eyebrow">Minecraft {report.target.minecraft} · Forge {report.target.forge}</p><h2>Source analysis report</h2></div>
    <dl className="grid-details">
      <div><dt>Source ZIP</dt><dd>{report.input_evidence.filename}</dd></div>
      <div><dt>Java files read</dt><dd>{analysis.parsedFiles} of {analysis.parsedFiles + analysis.unparsedFiles}</dd></div>
      <div><dt>Report items</dt><dd>{analysis.findingCount}</dd></div>
    </dl>
    <section className="stack">
      <h3>Backport checklist</h3>
      <ul>{nextSteps(report).map((step) => <li key={step}>{step}</li>)}</ul>
      <div><Button variant="secondary" onClick={() => downloadChecklist(report)}>Download checklist</Button></div>
    </section>
    <ReleaseCheck lookup={report.official_release_lookup} />
    {(canAdapt || report.adaptation_detail) && <section className="stack">
      <h3>Source changes for Forge 1.17.1</h3>
      {canAdapt && <form className="form" onSubmit={requestAdaptation}>
        <label className="check">
          <input type="checkbox" checked={adaptationApproved} disabled={adapting} onChange={(event) => setAdaptationApproved(event.target.checked)} />
          I have permission to adapt this source and have checked for official Forge 1.17.1 releases.
        </label>
        <div><Button disabled={!adaptationApproved || adapting}>{adapting ? "Starting adaptation…" : "Apply supported source changes"}</Button></div>
        {adaptationError && <p className="alert" role="alert">{adaptationError}</p>}
      </form>}
      {report.adaptation_detail && <p>{report.adaptation_detail}</p>}
      {adapted && <>
        <details open><summary>{adapted.changes.length} supported {adapted.changes.length === 1 ? "change" : "changes"}</summary>
          <ul>{adapted.changes.map((change, index) => <li key={index}><code>{change.file}:{change.line}</code> · {change.method}</li>)}</ul>
        </details>
        <div><a className={buttonClass()} href={`/api/v1/inspections/${jobId}/source/adapted`} download>Download adapted source ZIP</a></div>
        <p className="muted">The analysis below describes the original source. Building checks the adapted ZIP.</p>
      </>}
    </section>}
    {report.build_detail && !report.official_release_lookup && <p className="muted">You confirmed checking the publisher’s releases when you requested this build.</p>}
    <CompareSource revised={report} options={comparisonOptions} />
    {report.compile_check && <section>
      <h3>Java compile check</h3>
      <p><strong>{report.compile_check.status === "passed" ? "Passed" : report.compile_check.status === "failed" ? "Failed" : "Not run"}</strong> · {report.compile_check.detail}</p>
      {report.compile_check.files > 0 && <p className="muted">{report.compile_check.files} Java files · {report.compile_check.errors} errors</p>}
      {report.compile_check.diagnostics.length > 0 && <ul>
        {report.compile_check.diagnostics.map((diagnostic, index) => <li key={index}>
          <strong>{diagnostic.severity}</strong> · {diagnostic.message}
          {diagnostic.file && <><br /><code>{diagnostic.file}{diagnostic.line > 0 ? `:${diagnostic.line}` : ""}</code></>}
        </li>)}
      </ul>}
      <p className="muted">This check compiles Java only. It produces no installable mod file.</p>
    </section>}
    <section className="stack">
      <h3>Candidate build and game test</h3>
      <p>Build <strong>{report.verification.build.replaceAll("_", " ")}</strong>{report.build_detail && <> · {report.build_detail}</>}</p>
      <p aria-live="polite">Game test <strong>{report.verification.game_test.replaceAll("_", " ")}</strong></p>
      {canRequestBuild && <form className="form" onSubmit={requestBuild}>
        {!adapted && <div><a className={buttonClass()} href={`/api/v1/inspections/${jobId}/source`} download>Download source ZIP for review</a></div>}
        <p className="muted">Build this ZIP as it is. If you edit the source, upload the updated ZIP instead.</p>
        <label className="check">
          <input type="checkbox" checked={reviewed} disabled={building} onChange={(event) => setReviewed(event.target.checked)} />
          I reviewed this ZIP, included required licence notices, have permission to build and download it, and checked that the publisher offers no Forge 1.17.1 release.
        </label>
        <div><Button disabled={!reviewed || building}>{building ? "Starting build…" : "Build reviewed ZIP"}</Button></div>
        {buildError && <p className="alert" role="alert">{buildError}</p>}
      </form>}
      {report.game_test_recorded_at && <p className="muted">Reported by you on {new Date(report.game_test_recorded_at).toLocaleString()}.</p>}
      {report.verification.build === "passed" && report.candidate && <>
        <div><a className={buttonClass()} href={`/api/v1/inspections/${jobId}/candidate`} download>Download candidate JAR</a></div>
        <form className="form" onSubmit={saveGameTest}>
          <label className="field">Your Minecraft test result
            <select value={testStatus} disabled={savingTest} onChange={(event) => setTestStatus(event.target.value as typeof testStatus)}>
              <option value="not_run">Not run</option>
              <option value="passed">Passed</option>
              <option value="failed">Failed</option>
            </select>
          </label>
          <div><Button variant="secondary" disabled={savingTest || testStatus === report.verification.game_test}>
            {savingTest ? "Saving…" : "Save game test"}
          </Button></div>
          {testError && <p className="alert" role="alert">{testError}</p>}
        </form>
      </>}
    </section>
    {readiness.length > 0 && <section>
      <h3>What could block this backport</h3>
      <Findings items={readiness} labels={readinessText} />
    </section>}
    {projectDetails.length > 0 && <section>
      <h3>Dependencies and licence</h3>
      <Findings items={projectDetails} labels={projectText} />
    </section>}
    {report.forge_dependencies.length > 0 && <DependencyCheck jobId={jobId} dependencies={report.forge_dependencies} />}
    <section>
      <h3>Files and lines to review</h3>
      {codeFindings.length ? <Findings items={codeFindings} labels={codeText} /> : <p>The code checks found no issues in the files they could read.</p>}
      {analysis.findings.length < analysis.findingCount && <p className="muted">Showing {analysis.findings.length} of {analysis.findingCount} report items.</p>}
    </section>
    <section>
      <h3>Limitations</h3>
      <ul>{analysis.limitations.map((limitation) => <li key={limitation}>{limitation}</li>)}</ul>
    </section>
  </article>;
}
