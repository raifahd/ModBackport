import type { SourceReport } from "./api";

export const readinessText: Record<string, string> = {
  source_loader_unknown: "Confirm the project’s mod loader",
  source_loader_migration: "Loader migration required",
  source_loader_multiple: "Choose the Forge source set",
  source_target_excluded: "Required version excludes the target",
  source_target_unresolved: "Version range needs review",
  source_dependency_needs_release: "Find a compatible dependency release",
};

export const projectText: Record<string, string> = {
  source_loader_detected: "Detected loader",
  source_dependency_required: "Required dependency",
  source_dependency_optional: "Optional dependency",
  source_dependency_declared: "Declared dependency",
  source_licence_file: "Licence file",
  source_licence_declaration: "Declared licence",
  source_manifest_unreadable: "Mod metadata could not be read",
  source_metadata_limit: "Some project details were skipped because the report limit was reached",
};

export const codeText: Record<string, string> = {
  target_type_missing: "Class missing from the target",
  target_static_import_missing: "Static import missing from the target",
  target_static_method_missing: "Static method or argument count unavailable",
  target_static_field_or_type_missing: "Static field or nested class missing from the target",
  target_instance_method_missing: "Method or argument count unavailable",
  target_instance_field_missing: "Field missing from the target",
  source_file_too_large: "Source file is too large to read",
  source_parse_failed: "Source file could not be read",
};

export function nextSteps(report: SourceReport) {
  const lookup = report.official_release_lookup;
  const release = lookup?.status === "found"
    ? "Review the listed target release before starting a port."
    : lookup?.status === "not_found_on_modrinth"
      ? "No target release was listed for the selected Modrinth project. Check other official project listings if available."
      : "Check the official project listings for an existing Forge 1.17.1 release.";
  return [
    release,
    "Confirm permission to modify the source and verify compatible releases of required dependencies.",
    "Review the listed declarations and code locations before making changes.",
    "Build against Forge 37.1.1 with Java 16 and test the resulting mod in Minecraft 1.17.1.",
  ];
}

export function summarizeSource(report: SourceReport): string {
  const analysis = report.source_analysis;
  const steps = nextSteps(report).map((step) => `[ ] ${step}`);
  const lookup = report.official_release_lookup;
  const releases = lookup?.versions.map((version) => `- ${version.number} (${version.channel}) ${version.url}`) ?? [];
  const items = analysis.findings.map((item) => {
    const label = readinessText[item.code] ?? projectText[item.code] ?? codeText[item.code] ?? item.code;
    const location = item.file ? ` (${item.file}:${item.line}:${item.column})` : "";
    return `- ${label}${location}${item.symbol ? ` — ${item.symbol}` : ""}`;
  });
  return [
    `ModBackport checklist for ${report.input_evidence.filename}`,
    `Target: Minecraft ${report.target.minecraft}, Forge ${report.target.forge}, Java ${report.target.java}`,
    `Source SHA-256: ${report.input_evidence.sha256}`,
    `Java files read: ${analysis.parsedFiles}; unread: ${analysis.unparsedFiles}`,
    "", ...steps,
    ...(releases.length ? ["", "Modrinth target releases", ...releases] : []),
    "", `Report items (${analysis.findings.length} of ${analysis.findingCount})`, ...items,
    "", "Limitations", ...analysis.limitations.map((item) => `- ${item}`),
    ...(report.compile_check ? [
      "", `Java compile check: ${report.compile_check.status.replaceAll("_", " ")}`,
      report.compile_check.detail,
      ...report.compile_check.diagnostics.map((item) => {
        const location = item.file ? ` (${item.file}:${item.line})` : "";
        return `- ${item.severity}${location}: ${item.message}`;
      }),
    ] : []),
    "", `Installable build: ${report.verification.build.replaceAll("_", " ")}`,
    ...(report.build_detail ? [report.build_detail] : []),
    `Game test: ${report.verification.game_test.replaceAll("_", " ")}`,
    ...(report.game_test_recorded_at ? [`Reported by the owner at ${report.game_test_recorded_at}`] : []), "",
  ].join("\n");
}
