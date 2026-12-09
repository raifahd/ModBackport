import { Dashboard } from "@/components/dashboard";

export const dynamic = "force-dynamic";
export const metadata = { title: "Inspections" };
export default function DashboardPage() {
  const sourceAnalysisEnabled = process.env.SOURCE_ANALYSIS_ENABLED?.toLowerCase() === "true";
  const sourceCompileEnabled = sourceAnalysisEnabled && process.env.SOURCE_COMPILE_ENABLED?.toLowerCase() === "true";
  const sourceBuildEnabled = sourceAnalysisEnabled && process.env.SOURCE_BUILD_ENABLED?.toLowerCase() === "true";
  const sourceRecoveryEnabled = process.env.SOURCE_RECOVERY_ENABLED?.toLowerCase() === "true";
  return <div className="shell page"><p className="eyebrow">Forge 1.17.1</p><h1>Mod inspections</h1><Dashboard sourceAnalysisEnabled={sourceAnalysisEnabled} sourceCompileEnabled={sourceCompileEnabled} sourceBuildEnabled={sourceBuildEnabled} sourceRecoveryEnabled={sourceRecoveryEnabled} /></div>;
}
