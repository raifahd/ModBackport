"use client";

import { useState } from "react";
import { api, message, type Job, type Report, type SourceReport } from "@/lib/api";
import { codeText, readinessText } from "@/lib/source-checklist";
import { compareSourceReports } from "@/lib/source-comparison";
import { Button } from "./ui/button";

type Comparison = ReturnType<typeof compareSourceReports>;

export function CompareSource({ revised, options }: { revised: SourceReport; options: Job[] }) {
  const [previousId, setPreviousId] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<Comparison>();

  async function compare() {
    if (!previousId) return;
    setResult(undefined);
    setError("");
    setPending(true);
    try {
      const previous = await api<Report>(`/inspections/${previousId}/report`);
      if (!("source_analysis" in previous)) {
        setError("Choose an earlier source ZIP report.");
        return;
      }
      setResult(compareSourceReports(previous, revised));
    } catch (failure) {
      setError(message(failure));
    } finally {
      setPending(false);
    }
  }

  if (!options.length) return null;
  return <section className="stack">
    <h3>Compare with another source upload</h3>
    <label className="field">Earlier source report
      <select className="source-history-select" value={previousId} disabled={pending} onChange={(event) => {
        setPreviousId(event.target.value);
        setResult(undefined);
        setError("");
      }}>
        <option value="">Select a completed source report</option>
        {options.map((job) => <option key={job.id} value={job.id}>{job.filename} · {new Date(job.created_at).toLocaleString()}</option>)}
      </select>
    </label>
    <div><Button variant="secondary" onClick={compare} disabled={!previousId || pending}>{pending ? "Comparing…" : "Compare reports"}</Button></div>
    {error && <p className="alert" role="alert">{error}</p>}
    {result && <div className="stack" aria-live="polite">
      <p>{result.carriedOver} still reported · {result.newFindings.length} newly reported · {result.noLongerReported.length} no longer reported</p>
      <p className="muted">Java compile check: {result.previousCompile.replaceAll("_", " ")} → {result.revisedCompile.replaceAll("_", " ")}.</p>
      <p className="muted">Findings are matched by path and detail. Renamed files, skipped code, and changes to the analyzer can affect the comparison.</p>
      {result.sameArchive && <p className="muted">Both reports came from the same ZIP.</p>}
      {result.comparisonLimits && <p className="alert">At least one report has unread files or limited findings. Review the original reports before acting on the differences.</p>}
      {result.newFindings.length > 0 && <Difference title="Newly reported" findings={result.newFindings} />}
      {result.noLongerReported.length > 0 && <Difference title="No longer reported" findings={result.noLongerReported} />}
    </div>}
  </section>;
}

function Difference({ title, findings }: { title: string; findings: Comparison["newFindings"] }) {
  return <div>
    <h4>{title}</h4>
    <ul>{findings.map((finding, index) => <li key={index}>
      {codeText[finding.code] ?? readinessText[finding.code] ?? finding.code}{finding.symbol && <> · {finding.symbol}</>}
      {finding.file && <><br /><code>{finding.file}:{finding.line}</code></>}
    </li>)}</ul>
  </div>;
}
