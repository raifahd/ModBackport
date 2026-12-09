import type { SourceReport } from "./api";

type Finding = SourceReport["source_analysis"]["findings"][number];

const reviewCodes = new Set([
  "target_type_missing",
  "target_static_import_missing",
  "target_static_method_missing",
  "target_static_field_or_type_missing",
  "target_instance_method_missing",
  "target_instance_field_missing",
  "source_loader_unknown",
  "source_loader_migration",
  "source_loader_multiple",
  "source_target_excluded",
  "source_target_unresolved",
  "source_dependency_needs_release",
]);

function key(finding: Finding) {
  // Keep the path and evidence, but ignore line movement after editing nearby code.
  return JSON.stringify([finding.file, finding.code, finding.symbol]);
}

function compareCounts(items: Finding[], comparison: Finding[]) {
  const counts = new Map<string, number>();
  for (const finding of comparison) {
    const id = key(finding);
    counts.set(id, (counts.get(id) ?? 0) + 1);
  }
  const difference: Finding[] = [];
  for (const finding of items) {
    const id = key(finding);
    const remaining = counts.get(id) ?? 0;
    if (remaining) counts.set(id, remaining - 1);
    else difference.push(finding);
  }
  return difference;
}

export function compareSourceReports(previous: SourceReport, revised: SourceReport) {
  const previousFindings = previous.source_analysis.findings.filter((finding) => reviewCodes.has(finding.code));
  const revisedFindings = revised.source_analysis.findings.filter((finding) => reviewCodes.has(finding.code));
  const newFindings = compareCounts(revisedFindings, previousFindings);
  const noLongerReported = compareCounts(previousFindings, revisedFindings);
  const comparisonLimits = [previous, revised].some(({ source_analysis: analysis }) =>
    analysis.unparsedFiles > 0 || analysis.findings.length < analysis.findingCount ||
    analysis.findings.some((item) => item.code === "source_manifest_unreadable" || item.code === "source_metadata_limit"));
  return {
    newFindings,
    noLongerReported,
    carriedOver: revisedFindings.length - newFindings.length,
    comparisonLimits,
    sameArchive: previous.input_evidence.sha256 === revised.input_evidence.sha256,
    previousCompile: previous.compile_check?.status ?? "not_run",
    revisedCompile: revised.compile_check?.status ?? "not_run",
  };
}
