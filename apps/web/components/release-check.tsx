import type { DependencyLookup, Lookup } from "@/lib/api";

const lookupText = {
  found: "Versions listed for Forge 1.17.1",
  not_found_on_modrinth: "No Forge 1.17.1 version found for this project",
  identity_unknown: "Modrinth project could not be identified",
  unavailable: "Modrinth lookup unavailable",
};

const rangeText = {
  matches: "Listed version matches the declared ranges",
  excluded: "Listed version is outside a declared range",
  unknown: "Version range needs review",
};

export function ReleaseCheck({ lookup, rangeMatches }: { lookup?: Lookup | null; rangeMatches?: DependencyLookup["range_matches"] }) {
  if (!lookup) return <section>
    <h3>Modrinth release check</h3>
    <p className="muted">No public project was supplied for this source ZIP.</p>
  </section>;
  const lookupSkipped = lookup.reason === "project_not_specified";
  return <section>
      <h3>Modrinth release check</h3>
      <p>{lookupSkipped ? "Release lookup skipped" : lookupText[lookup.status]}</p>
      {lookup.title && <p>{lookup.title} · {lookup.match_method === "file_hash" ? "Matched by file hash" : "User-selected project"}</p>}
      {lookup.checked_at && <p className="muted">Checked {new Date(lookup.checked_at).toLocaleString()}</p>}
      {lookupSkipped
        ? <p className="muted">Enter the public Modrinth project ID or slug to check for a release.</p>
        : lookup.reason && <p className="muted">{lookup.reason.replaceAll("_", " ")}</p>}
      {lookup.versions.length > 0 && <ul>
        {lookup.versions.map((version) => <li key={version.id}><a className="text-link" href={version.url}>{version.number}</a> · {version.channel}
          {rangeMatches?.[version.id] && <> · {rangeText[rangeMatches[version.id]]}</>}
          {version.files.length > 0 && <ul>{version.files.map((file) => <li key={file.url}><a className="text-link" href={file.url}>{file.filename}</a> · {file.size.toLocaleString()} bytes</li>)}</ul>}
        </li>)}
      </ul>}
    </section>;
}
