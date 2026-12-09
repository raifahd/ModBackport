import { useState, type FormEvent } from "react";
import { unzipSync } from "fflate";
import { api, message } from "@/lib/api";
import type { components } from "@/lib/generated";
import { Button } from "./ui/button";

type Match = components["schemas"]["PackFileLookup"];
type ModFile = { path: string; sha512?: string };
type Row = ModFile & { match?: Match };

function readIndex(data: ArrayBuffer) {
  let hasOverrides = false;
  let foundIndex = false;
  const contents = unzipSync(new Uint8Array(data), {
    filter(entry) {
      if (/^(?:(?:client|server)-)?overrides\/./.test(entry.name)) hasOverrides = true;
      if (entry.name !== "modrinth.index.json") return false;
      if (foundIndex || !entry.originalSize || entry.originalSize > 1024 * 1024) {
        throw new Error("The modpack index is duplicated or too large.");
      }
      foundIndex = true;
      return true;
    },
  });
  if (!Object.hasOwn(contents, "modrinth.index.json")) throw new Error("Choose a Modrinth .mrpack export.");
  const index = JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(contents["modrinth.index.json"]));
  if (index?.game !== "minecraft" || index.formatVersion !== 1 || !Array.isArray(index.files)) {
    throw new Error("The Modrinth index format is unsupported.");
  }
  const files: ModFile[] = [];
  const seen = new Set<string>();
  for (const entry of index.files) {
    const path = entry?.path;
    if (typeof path !== "string" || path.length > 255 || !/^mods\/[^/\\\x00-\x1f\x7f]+\.jar$/i.test(path)) continue;
    if (seen.has(path)) throw new Error("The modpack index lists the same mod path twice.");
    seen.add(path);
    const sha512 = entry.hashes?.sha512;
    files.push({ path, sha512: typeof sha512 === "string" && /^[\da-f]{128}$/i.test(sha512) ? sha512.toLowerCase() : undefined });
  }
  if (!files.length) throw new Error("The Modrinth index lists no JAR files in its mods folder.");
  if (files.length > 384) throw new Error("This check supports up to 384 indexed mods per pack.");
  return { files, hasOverrides, otherFiles: index.files.length - files.length };
}

export function ModpackCheck() {
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [report, setReport] = useState<{ rows: Row[]; hasOverrides: boolean; otherFiles: number }>();

  async function check(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const file = new FormData(event.currentTarget).get("modpack");
    if (!(file instanceof File)) return;
    setPending(true);
    setReport(undefined);
    setError("");
    try {
      if (file.size > 32 * 1024 * 1024) throw new Error("Choose a .mrpack export up to 32 MiB.");
      const { files, hasOverrides, otherFiles } = readIndex(await file.arrayBuffer());
      const hashes = [...new Set(files.flatMap(({ sha512 }) => sha512 ? [sha512] : []))];
      const matches: Record<string, Match> = {};
      setReport({ rows: files, hasOverrides, otherFiles });
      for (let offset = 0; offset < hashes.length; offset += 64) {
        Object.assign(matches, await api<Record<string, Match>>("/modrinth/modpack-files", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ hashes: hashes.slice(offset, offset + 64) }),
        }));
        setReport({ rows: files.map((row) => ({ ...row, match: row.sha512 ? matches[row.sha512] : undefined })), hasOverrides, otherFiles });
      }
    } catch (failure) {
      setError(message(failure));
    } finally {
      setPending(false);
    }
  }

  return <section className="panel stack">
    <h2>Check a Modrinth modpack</h2>
    <form className="form" onSubmit={check}>
      <label className="field">Modrinth modpack (.mrpack)
        <input type="file" accept=".mrpack" name="modpack" required disabled={pending} />
      </label>
      <p className="muted">The pack stays in your browser. The check sends its mod file hashes to Modrinth to look for Forge 1.17.1 releases.</p>
      <div><Button type="submit" disabled={pending}>{pending ? "Checking pack…" : "Check pack releases"}</Button></div>
    </form>
    {error && <p className="alert" role="alert">{error}</p>}
    {report && <>
      <p role="status">{report.rows.filter(({ match }) => match?.status === "found").length} of {report.rows.length} indexed mods have a listed Forge 1.17.1 version.</p>
      {(report.hasOverrides || report.otherFiles > 0) && <p className="muted">Overrides and files outside the indexed mod JARs need separate review.</p>}
      <ul>{report.rows.map(({ path, sha512, match }) => <li key={path}>
        <strong>{path.slice("mods/".length)}</strong>{" · "}
        {match?.status === "found" && match.url ? <a href={match.url}>{match.version} ({match.channel})</a>
          : match?.status === "not_found_on_modrinth" ? "No Forge 1.17.1 version listed on Modrinth"
          : match?.status === "identity_unknown" ? "Modrinth could not identify this file"
          : !sha512 ? "SHA-512 missing from index"
          : pending ? "Checking…" : "Check incomplete"}
      </li>)}</ul>
      <p className="muted">Listed versions still need dependency checks and a game test together.</p>
    </>}
  </section>;
}
