import type { JarReport } from "@/lib/api";

const lookupText = {
  found: "Versions listed for Forge 1.17.1",
  not_found_on_modrinth: "No Forge 1.17.1 version found for this project",
  identity_unknown: "Modrinth project could not be identified",
  unavailable: "Modrinth lookup unavailable",
};

function list(values: string[]) {
  return values.join(", ") || "No declaration found";
}

export function ReportView({ report }: { report: JarReport }) {
  const { input_evidence: input, metadata, official_release_lookup: lookup, verification } = report;
  const blockers = report.findings.filter((finding) => finding.severity === "error");
  const lookupSkipped = lookup.reason === "project_not_specified";
  return <article className="panel stack report">
    <div><p className="eyebrow">Forge {report.target.forge} · Java {report.target.java}</p><h2>Compatibility report</h2></div>
    <section aria-label="Target assessment">
      <h3>{blockers.length ? "This JAR has blockers for Forge 1.17.1" : "Runtime compatibility is unverified"}</h3>
      {blockers.length > 0 && <ul>{blockers.map((finding) => <li key={finding.code}>{finding.message}</li>)}</ul>}
      <p className="muted">Builds and game tests have not been run for this JAR.</p>
    </section>
    <dl className="grid-details">
      <div><dt>Archive</dt><dd>{input.filename}</dd></div>
      <div><dt>Loader evidence</dt><dd>{metadata.loader}</dd></div>
      <div><dt>Highest Java class major</dt><dd>{metadata.highest_class_major ?? "Unknown"}</dd></div>
    </dl>
    <dl><dt>SHA-256</dt><dd><code>{input.sha256}</code></dd><dt>Size</dt><dd>{input.size.toLocaleString()} bytes</dd></dl>
    <section>
      <h3>Modrinth release check</h3>
      <p>{lookupSkipped ? "Release lookup skipped" : lookupText[lookup.status]}</p>
      {lookup.title && <p>{lookup.title} · {lookup.match_method === "file_hash" ? "Matched by file hash" : "User-selected project"}</p>}
      {lookup.checked_at && <p className="muted">Checked {new Date(lookup.checked_at).toLocaleString()}</p>}
      {lookupSkipped
        ? <p className="muted">Enter a Modrinth project ID or slug in the upload form and select Check releases. The project check works without uploading the JAR again.</p>
        : lookup.reason && <p className="muted">{lookup.reason.replaceAll("_", " ")}</p>}
      {lookup.versions.length > 0 && <ul>
        {lookup.versions.map((version) => <li key={version.id}><a className="text-link" href={version.url}>{version.number}</a> · {version.channel}
          {version.files.length > 0 && <ul>{version.files.map((file) => <li key={file.url}><a className="text-link" href={file.url}>{file.filename}</a> · {file.size.toLocaleString()} bytes</li>)}</ul>}
        </li>)}
      </ul>}
    </section>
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
    <section>
      <h3>Verification</h3>
      <dl className="grid-details"><div><dt>Build</dt><dd>{verification.build === "not_run" ? "Not run" : verification.build}</dd></div><div><dt>Game test</dt><dd>{verification.game_test === "not_run" ? "Not run" : verification.game_test}</dd></div></dl>
    </section>
  </article>;
}
