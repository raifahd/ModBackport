import { useState } from "react";
import { ReleaseCheck } from "./release-check";
import { api, message, type JarReport } from "@/lib/api";
import { Button, buttonClass } from "./ui/button";
import { AdaptationChanges, CandidateDownload } from "./candidate-download";

function list(values: string[]) {
  return values.join(", ") || "No declaration found";
}

export function ReportView({ jobId, report, onAnalyze, onReport }: {
  jobId: string;
  report: JarReport;
  onAnalyze?: (job: { id: string }) => void;
  onReport: (result: JarReport) => void;
}) {
  const { input_evidence: input, metadata, official_release_lookup: lookup, verification } = report;
  const blockers = report.findings.filter((finding) => finding.severity === "error");
  const [analyzing, setAnalyzing] = useState(false);
  const [analysisError, setAnalysisError] = useState("");

  async function analyzeSource() {
    if (!onAnalyze) return;
    setAnalyzing(true);
    setAnalysisError("");
    try {
      onAnalyze(await api<{ id: string }>(`/inspections/${jobId}/recovered-source/analysis`, { method: "POST" }));
    } catch (failure) {
      setAnalysisError(message(failure));
    } finally {
      setAnalyzing(false);
    }
  }
  return <article className="panel stack report">
    <div><p className="eyebrow">Forge {report.target.forge} · Java {report.target.java}</p><h2>Compatibility report</h2></div>
    {report.build_detail && <section aria-label="Backport result" className="stack">
      <h3>{verification.build === "passed" ? "Backport ready to download" : "Backport needs more work"}</h3>
      <p>{report.build_detail}</p>
      {report.candidate && <p aria-live="polite">Game test <strong>{verification.game_test.replaceAll("_", " ")}</strong></p>}
      <CandidateDownload jobId={jobId} report={report} onReport={onReport} />
    </section>}
    {report.adaptation_detail && <section className="stack">
      <h3>Source changes for Forge 1.17.1</h3>
      <p>{report.adaptation_detail}</p>
      {report.adapted_source && <AdaptationChanges jobId={jobId} adapted={report.adapted_source} />}
    </section>}
    <section aria-label="Target assessment">
      <h3>{blockers.length ? "Original JAR blockers for Forge 1.17.1" : "Runtime compatibility is unverified"}</h3>
      {blockers.length > 0 && <ul>{blockers.map((finding) => <li key={finding.code}>{finding.message}</li>)}</ul>}
      <p className="muted">These checks describe the original upload. Any backport is built and tested separately.</p>
    </section>
    <dl className="grid-details">
      <div><dt>Archive</dt><dd>{input.filename}</dd></div>
      <div><dt>Loader evidence</dt><dd>{metadata.loader}</dd></div>
      <div><dt>Highest Java class major</dt><dd>{metadata.highest_class_major ?? "Unknown"}</dd></div>
    </dl>
    <dl><dt>SHA-256</dt><dd><code>{input.sha256}</code></dd><dt>Size</dt><dd>{input.size.toLocaleString()} bytes</dd></dl>
    <ReleaseCheck lookup={lookup} />
    {report.recovery_detail && <section className="stack">
      <h3>Source recovery</h3>
      <p>{report.recovery_detail}</p>
      {report.recovered_source && <>
        {metadata.manifest.mixinconfigs && <p>This JAR declares Mixins, which change Minecraft code at runtime. The automatic builder needs custom support to carry those changes into a backport.</p>}
        <div><a className={buttonClass()} href={`/api/v1/inspections/${jobId}/recovered-source`} download>Download recovered source ZIP</a></div>
        {onAnalyze && <>
          <p className="muted">Analysis creates its own private inspection with a separate expiry.</p>
          <div><Button variant="secondary" onClick={analyzeSource} disabled={analyzing}>{analyzing ? "Starting analysis…" : "Analyze recovered source"}</Button></div>
          {analysisError && <p className="alert" role="alert">{analysisError}</p>}
        </>}
      </>}
    </section>}
    <section>
      <h3>Metadata and dependencies</h3>
      <dl>
        <dt>Metadata sources</dt><dd>{list(metadata.sources)}</dd>
        <dt>Loader markers</dt><dd>{list(metadata.loader_markers)}</dd>
        <dt>Minecraft declarations</dt><dd>{list(metadata.minecraft_constraints)}</dd>
        <dt>Loader declarations</dt><dd>{list(metadata.loader_constraints)}</dd>
        <dt>Licence evidence</dt><dd>{list(metadata.licences)}</dd>
        <dt>Mods</dt><dd>{list(metadata.mods.map((mod) => [mod.id, mod.version].filter(Boolean).join(" ")))}</dd>
        <dt>Dependencies</dt><dd>{metadata.dependencies.length ? <ul>{metadata.dependencies.map((dep, index) => <li key={index}>{dep.owner} → {dep.id} {dep.constraint} {dep.required === true ? "(required)" : dep.required === false ? "(optional)" : ""} {dep.side}</li>)}</ul> : "No declaration found"}</dd>
      </dl>
      {Object.keys(metadata.manifest).length > 0 && <details><summary>Manifest fields</summary><dl>{Object.entries(metadata.manifest).map(([key, value]) => <div key={key}><dt>{key}</dt><dd>{value}</dd></div>)}</dl></details>}
    </section>
    <section>
      <h3>Java class headers</h3>
      <p>{metadata.java_evidence === "above_java_16" ? "Some class files selected by standard Java 16 lookup need a newer Java version." : metadata.java_evidence === "headers_within_java_16" ? "The inspected class files selected by standard Java 16 lookup are within its version limit." : "The inspection could not confirm the version of every class file Java 16 would select."}</p>
      {!!metadata.java_target_headers?.above_target_count && <details>
        <summary>{metadata.java_target_headers.above_target_count} class files above Java 16’s version limit</summary>
        <ul>{metadata.java_target_headers.examples.map((entry) => <li key={entry.path}><code>{entry.path}</code> · Java {entry.major - 44}</li>)}</ul>
        {metadata.java_target_headers.above_target_count > metadata.java_target_headers.examples.length && <p className="muted">Showing {metadata.java_target_headers.examples.length} examples.</p>}
      </details>}
      <ul>{Object.entries(metadata.class_major_by_location).flatMap(([location, majors]) => Object.entries(majors).map(([major, count]) => <li key={`${location}-${major}`}>{location} · major {major} · {count} classes</li>))}</ul>
    </section>
    <section>
      <h3>Findings</h3>
      {report.findings.length ? <ul>{report.findings.map((finding) => <li key={finding.code}><strong>{finding.severity.toUpperCase()}</strong> · {finding.message} {finding.evidence.length > 0 && <span className="muted">({finding.evidence.join(", ")})</span>}</li>)}</ul> : <p>No findings from the checks performed.</p>}
    </section>
    <section>
      <h3>Limitations</h3>
      <ul>{report.limitations.map((limitation) => <li key={limitation}>{limitation}</li>)}</ul>
      <ul>{Object.entries(metadata.skipped).map(([code, count]) => <li key={code}>{code.replaceAll("_", " ")} · {count}</li>)}</ul>
    </section>
    {!report.build_detail && <section>
      <h3>Verification</h3>
      <dl className="grid-details"><div><dt>Build</dt><dd>{verification.build === "not_run" ? "Not run" : verification.build}</dd></div><div><dt>Game test</dt><dd>{verification.game_test === "not_run" ? "Not run" : verification.game_test}</dd></div></dl>
    </section>}
  </article>;
}
