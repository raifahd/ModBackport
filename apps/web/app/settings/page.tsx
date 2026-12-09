import { Settings } from "@/components/settings";

export const metadata = { title: "Account settings" };
export default function SettingsPage() {
  return <div className="shell page"><h1>Account settings</h1><Settings /></div>;
}
