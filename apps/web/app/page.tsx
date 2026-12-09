import Link from "next/link";
import { buttonClass } from "@/components/ui/button";

export default function Home() {
  return <div className="shell">
    <section className="hero">
      <div>
        <p className="eyebrow">Minecraft Java Edition · Forge 1.17.1</p>
        <h1>Know what your mod needs to run on <em>Forge 1.17.1.</em></h1>
        <p className="lead">Inspect a mod JAR for loader metadata, dependency declarations and Java class versions. Check Modrinth for an existing release and review the evidence in a private report.</p>
        <div className="actions"><Link className={buttonClass()} href="/register">Create an account <span aria-hidden="true">↗</span></Link><Link className={buttonClass("secondary")} href="/login">Sign in</Link></div>
      </div>
      <div className="target-art" aria-hidden="true">
        <div className="target-orbit orbit-one" /><div className="target-orbit orbit-two" />
        <div className="target-core"><span>FORGE</span><strong>1.17.1</strong><small>JAVA 16</small></div>
      </div>
    </section>
    <section aria-label="Inspection coverage" className="capabilities">
      <article><span className="symbol" aria-hidden="true">⌕</span><h2>Look up releases</h2><p>Find stable and prerelease builds for your selected Modrinth project.</p></article>
      <article><span className="symbol" aria-hidden="true">▤</span><h2>Inspect the archive</h2><p>Review mod IDs, declared constraints, licence evidence and Java class-file headers.</p></article>
      <article><span className="symbol" aria-hidden="true">◇</span><h2>Read the evidence</h2><p>See what the inspection found and where a source review, build or game test would still be needed.</p></article>
    </section>
  </div>;
}
