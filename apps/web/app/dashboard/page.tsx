import { Dashboard } from "@/components/dashboard";

export const dynamic = "force-dynamic";
export const metadata = { title: "Inspections" };
export default function DashboardPage() {
  return <div className="shell page"><p className="eyebrow">Forge 1.17.1</p><h1>Mod inspections</h1><Dashboard sourceAnalysisEnabled={process.env.SOURCE_ANALYSIS_ENABLED?.toLowerCase() === "true"} /></div>;
}
