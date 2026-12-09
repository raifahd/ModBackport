import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";
import "./globals.css";

export const metadata: Metadata = {
  title: { default: "ModBackport · Forge compatibility", template: "%s · ModBackport" },
  description: "Inspect Minecraft Java Edition mods for Forge 1.17.1.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return <html lang="en"><body>
    <a className="skip-link" href="#main">Skip to content</a>
    <header className="site-header">
      <nav className="shell nav" aria-label="Main navigation">
        <Link href="/" className="brand"><span aria-hidden="true" className="brand-mark">▦</span>ModBackport</Link>
        <div className="nav-links"><Link href="/dashboard">Dashboard</Link><Link href="/settings">Account</Link></div>
      </nav>
    </header>
    <main id="main">{children}</main>
    <footer className="shell footer"><span>ModBackport</span><span>Minecraft Java Edition · Forge 1.17.1</span></footer>
  </body></html>;
}
