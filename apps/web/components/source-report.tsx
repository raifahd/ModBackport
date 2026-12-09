import type { SourceReport } from "@/lib/api";

const findingText: Record<string, string> = {
  target_type_missing: "Class missing from the target",
  target_static_import_missing: "Static import missing from the target",
  target_static_method_missing: "Static method or argument count unavailable",
  target_static_field_or_type_missing: "Static field or nested class missing from the target",
  target_instance_method_missing: "Method or argument count unavailable",
  target_instance_field_missing: "Field missing from the target",
  source_file_too_large: "Source file is too large to read",
  source_parse_failed: "Source file could not be read",
};

export function SourceReportView({ report }: { report: SourceReport }) {
  const analysis = report.source_analysis;
  return <article className="panel stack report">
    <div><p className="eyebrow">Minecraft {report.target.minecraft} · Forge {report.target.forge}</p><h2>Source analysis report</h2></div>
    <dl className="grid-details">
      <div><dt>Source ZIP</dt><dd>{report.input_evidence.filename}</dd></div>
      <div><dt>Java files read</dt><dd>{analysis.parsedFiles} of {analysis.parsedFiles + analysis.unparsedFiles}</dd></div>
      <div><dt>Findings</dt><dd>{analysis.findingCount}</dd></div>
    </dl>
    <section>
      <h3>Files and lines to review</h3>
      {analysis.findings.length ? <ul>{analysis.findings.map((finding, index) => <li key={index}>
        <strong>{findingText[finding.code] ?? finding.code.replaceAll("_", " ")}</strong><br />
        <code>{finding.file}:{finding.line}:{finding.column}</code>
        {finding.symbol && <><br /><code>{finding.symbol}</code></>}
      </li>)}</ul> : <p>The checks found no issues in the files they could read.</p>}
      {analysis.findings.length < analysis.findingCount && <p className="muted">Showing {analysis.findings.length} of {analysis.findingCount} findings.</p>}
    </section>
    <section>
      <h3>Limitations</h3>
      <ul>{analysis.limitations.map((limitation) => <li key={limitation}>{limitation}</li>)}</ul>
      <p className="muted">Build {report.verification.build === "not_run" ? "not run" : report.verification.build}. Game test {report.verification.game_test === "not_run" ? "not run" : report.verification.game_test}.</p>
    </section>
  </article>;
}
