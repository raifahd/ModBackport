import type { SourceReport } from "@/lib/api";

const metadataText: Record<string, string> = {
  source_dependency_required: "Required dependency",
  source_dependency_optional: "Optional dependency",
  source_dependency_declared: "Declared dependency",
  source_licence_file: "Licence file",
  source_licence_declaration: "Declared licence",
  source_manifest_unreadable: "Mod metadata could not be read",
  source_metadata_limit: "Some project details were skipped because the report limit was reached",
};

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
  const projectDetails = analysis.findings.filter((finding) => Object.hasOwn(metadataText, finding.code));
  const codeFindings = analysis.findings.filter((finding) => !Object.hasOwn(metadataText, finding.code));
  return <article className="panel stack report">
    <div><p className="eyebrow">Minecraft {report.target.minecraft} · Forge {report.target.forge}</p><h2>Source analysis report</h2></div>
    <dl className="grid-details">
      <div><dt>Source ZIP</dt><dd>{report.input_evidence.filename}</dd></div>
      <div><dt>Java files read</dt><dd>{analysis.parsedFiles} of {analysis.parsedFiles + analysis.unparsedFiles}</dd></div>
      <div><dt>Report items</dt><dd>{analysis.findingCount}</dd></div>
    </dl>
    {projectDetails.length > 0 && <section>
      <h3>Dependencies and licence</h3>
      <ul>{projectDetails.map((finding, index) => <li key={index}>
        <strong>{metadataText[finding.code]}</strong>{finding.symbol && <> · {finding.symbol}</>}
        {finding.file && <><br /><code>{finding.file}{finding.code === "source_licence_file" ? "" : `:${finding.line}`}</code></>}
      </li>)}</ul>
    </section>}
    <section>
      <h3>Files and lines to review</h3>
      {codeFindings.length ? <ul>{codeFindings.map((finding, index) => <li key={index}>
        <strong>{findingText[finding.code] ?? finding.code.replaceAll("_", " ")}</strong><br />
        <code>{finding.file}:{finding.line}:{finding.column}</code>
        {finding.symbol && <><br /><code>{finding.symbol}</code></>}
      </li>)}</ul> : <p>The code checks found no issues in the files they could read.</p>}
      {analysis.findings.length < analysis.findingCount && <p className="muted">Showing {analysis.findings.length} of {analysis.findingCount} findings.</p>}
    </section>
    <section>
      <h3>Limitations</h3>
      <ul>{analysis.limitations.map((limitation) => <li key={limitation}>{limitation}</li>)}</ul>
      <p className="muted">Build {report.verification.build === "not_run" ? "not run" : report.verification.build}. Game test {report.verification.game_test === "not_run" ? "not run" : report.verification.game_test}.</p>
    </section>
  </article>;
}
