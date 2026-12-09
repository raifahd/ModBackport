"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { Button, buttonClass } from "@/components/ui/button";
import { api, ApiError, message, type Job, type JobEvent, type JobPage, type Report } from "@/lib/api";
import { ReportView } from "./report";
import { ModpackCheck } from "./modpack-check";
import { SourceReportView } from "./source-report";
import { UploadForm } from "./upload-form";

const active = (job: Job) => ["queued", "running", "retrying"].includes(job.status);

export function Dashboard({ sourceAnalysisEnabled, sourceCompileEnabled, sourceBuildEnabled, sourceRecoveryEnabled }: {
  sourceAnalysisEnabled: boolean;
  sourceCompileEnabled: boolean;
  sourceBuildEnabled: boolean;
  sourceRecoveryEnabled: boolean;
}) {
  const [history, setHistory] = useState<JobPage>();
  const [selected, setSelected] = useState<string>();
  const [error, setError] = useState("");
  const [anonymous, setAnonymous] = useState(false);
  const refresh = useCallback(async () => {
    try {
      const result = await api<JobPage>("/inspections");
      setHistory(result);
      setSelected((previous) => previous ?? result.items[0]?.id);
      setError("");
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 401) setAnonymous(true);
      else setError(message(failure));
    }
  }, []);

  useEffect(() => { void refresh(); }, [refresh]);

  async function more() {
    if (!history?.next_cursor) return;
    try {
      const page = await api<JobPage>(`/inspections?cursor=${history.next_cursor}`);
      setHistory((previous) => ({ items: [...previous?.items ?? [], ...page.items], next_cursor: page.next_cursor }));
    } catch (failure) {
      setError(message(failure));
    }
  }

  function openInspection(job: { id: string }) {
    setSelected(job.id);
    void refresh();
  }

  if (anonymous) return <div className="panel stack"><p>Sign in to access your private inspections.</p><div><Link className={buttonClass()} href="/login">Sign in</Link></div></div>;
  if (!history) return error ? <div className="stack"><p role="alert" className="alert">{error}</p><div><Button onClick={refresh}>Try again</Button></div></div> : <p role="status" className="muted">Loading your inspections…</p>;
  return <div className="dashboard">
    <aside className="stack">
      <ModpackCheck />
      <UploadForm sourceAnalysisEnabled={sourceAnalysisEnabled} sourceCompileEnabled={sourceCompileEnabled} sourceBuildEnabled={sourceBuildEnabled} sourceRecoveryEnabled={sourceRecoveryEnabled} onCreate={openInspection} />
      <section className="panel">
        <h2>Inspection history</h2>
        {history.items.length === 0 && <p className="muted">Your inspections will appear here.</p>}
        <ul className="job-list">{history.items.map((job) => <li key={job.id}>
          <button type="button" aria-current={selected === job.id} onClick={() => setSelected(job.id)}>
            <span className="block">{job.filename}</span><span className="status">{job.status}</span>
          </button>
        </li>)}</ul>
        {history.next_cursor && <Button variant="secondary" onClick={more}>Load older inspections</Button>}
        {error && <p role="alert" className="alert">{error}</p>}
      </section>
    </aside>
    <div>
      {selected ? <Inspection key={selected} id={selected} sourceComparisons={history.items.filter(
        (item) => item.id !== selected && item.status === "completed" && item.filename.toLowerCase().endsWith(".zip")
      )} onAnalyze={sourceAnalysisEnabled ? openInspection : undefined} onBuild={sourceBuildEnabled ? openInspection : undefined} onStatus={(job) => {
        setHistory((previous) => previous && ({ ...previous, items: previous.items.map((item) => item.id === job.id ? job : item) }));
      }} onDelete={() => { setSelected(undefined); void refresh(); }} /> :
      <section className="panel stack"><h2>Inspection details</h2><p className="muted">Choose a JAR to start a private inspection.</p></section>}
    </div>
  </div>;
}

const failureMessages: Record<string, string> = {
  archive_entry_limit: "The JAR has too many archive entries.",
  archive_expansion_limit: "The JAR exceeds the allowed decompressed size or compression ratio.",
  invalid_archive: "The JAR is malformed or incomplete.",
  invalid_source_archive: "This ZIP could not be read. Check that it contains Java source and stays within the archive limits.",
  archive_size_limit: "The archive exceeds the size limit.",
  unsafe_archive_entry: "The JAR contains an unsafe or duplicate entry.",
  unsupported_archive_entry: "The JAR contains an encrypted entry or an unsupported compression format.",
  metadata_size_limit: "An archive metadata file exceeds the size limit.",
};

function Inspection({ id, sourceComparisons, onAnalyze, onBuild, onStatus, onDelete }: {
  id: string;
  sourceComparisons: Job[];
  onAnalyze?: (job: { id: string }) => void;
  onBuild?: (job: { id: string }) => void;
  onStatus: (job: Job) => void;
  onDelete: () => void;
}) {
  const [job, setJob] = useState<Job>();
  const [events, setEvents] = useState<JobEvent[]>([]);
  const [report, setReport] = useState<Report>();
  const [error, setError] = useState("");
  const [deleting, setDeleting] = useState(false);
  const [reload, setReload] = useState(0);

  useEffect(() => {
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout>;
    async function poll() {
      try {
        const next = await api<Job>(`/inspections/${id}`);
        const updates = await api<JobEvent[]>(`/inspections/${id}/events`);
        const result = next.status === "completed" ? await api<Report>(`/inspections/${id}/report`) : undefined;
        if (cancelled) return;
        setJob(next);
        onStatus(next);
        setEvents(updates);
        setReport(result);
        setError("");
        if (active(next)) timer = setTimeout(poll, 2000);
      } catch (failure) {
        if (!cancelled) setError(message(failure));
      }
    }
    void poll();
    return () => { cancelled = true; clearTimeout(timer); };
    // Selection owns the poll lifetime. Status updates can render the parent without restarting the request loop.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id, reload]);

  async function remove() {
    if (!job || !window.confirm("Delete this private upload and its results?")) return;
    setDeleting(true);
    try {
      await api(`/uploads/${job.upload_id}`, { method: "DELETE" });
      onDelete();
    } catch (failure) {
      setError(message(failure));
    } finally {
      setDeleting(false);
    }
  }

  return <div className="stack">
    <section className="panel stack events">
      <div aria-live="polite">
        <h2>{job?.filename ?? "Inspection details"}</h2>
        <p className="muted">{job ? `${job.status} · ${job.stage.replaceAll("_", " ")}` : "Loading inspection…"}</p>
        {job?.status === "failed" && <p className="alert">{failureMessages[job.error_code ?? ""] ?? "Inspection stopped before a report could be written."}</p>}
      </div>
      {error && <div className="stack"><p className="alert" role="alert">{error}</p><div><Button variant="secondary" onClick={() => setReload((n) => n + 1)}>Refresh inspection</Button></div></div>}
      {events.length > 0 && <details open><summary>Inspection log</summary><ul>{events.map((event) => <li key={event.sequence}>{event.message}</li>)}</ul></details>}
      {job && <div><Button variant="secondary" onClick={remove} disabled={deleting}>{deleting ? "Deleting…" : "Delete upload"}</Button></div>}
    </section>
    {report && ("source_analysis" in report ? <SourceReportView jobId={id} report={report} onReport={setReport} comparisonOptions={sourceComparisons} onBuild={onBuild} onAdapt={onAnalyze} /> : <ReportView jobId={id} report={report} onReport={setReport} onAnalyze={onAnalyze} />)}
  </div>;
}
