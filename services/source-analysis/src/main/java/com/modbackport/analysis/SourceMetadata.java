package com.modbackport.analysis;

import static java.nio.charset.StandardCharsets.UTF_8;

import java.io.IOException;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import org.tomlj.Toml;
import org.tomlj.TomlArray;
import org.tomlj.TomlPosition;
import org.tomlj.TomlTable;

final class SourceMetadata {
    private static final int MAX_MANIFEST_BYTES = 64 * 1024;
    private static final int MAX_MANIFESTS = 16;
    private static final int MAX_FINDINGS = 150;
    private static final Set<String> LICENCE_NAMES = Set.of("license", "licence", "copying");

    static boolean accepts(String path) {
        return isManifest(path) || isLicence(path);
    }

    static List<SourceScanner.Finding> inspect(List<SourceFiles.Entry> entries) {
        var findings = new ArrayList<SourceScanner.Finding>();
        int manifests = 0;
        boolean truncated = false;
        for (var entry : entries) {
            if (findings.size() >= MAX_FINDINGS - 1) {
                truncated = true;
                break;
            }
            if (isLicence(entry.path())) {
                findings.add(finding(entry.path(), null, "source_licence_file", ""));
            } else if (++manifests > MAX_MANIFESTS) {
                truncated = true;
            } else {
                readManifest(entry, findings);
            }
        }
        if (truncated || findings.size() >= MAX_FINDINGS - 1) {
            findings.add(finding("", null, "source_metadata_limit", ""));
        }
        return findings;
    }

    private static void readManifest(SourceFiles.Entry entry, List<SourceScanner.Finding> findings) {
        String path = entry.path();
        if (entry.size() > MAX_MANIFEST_BYTES) {
            findings.add(finding(path, null, "source_manifest_unreadable", ""));
            return;
        }
        try {
            var manifest = Toml.parse(new String(entry.read(MAX_MANIFEST_BYTES), UTF_8));
            if (manifest.hasErrors()) {
                findings.add(finding(path, manifest.errors().get(0).position(), "source_manifest_unreadable", ""));
                return;
            }
            String licence = bounded(manifest.get("license"));
            if (!licence.isEmpty()) {
                findings.add(finding(path, manifest.inputPositionOf("license"), "source_licence_declaration", licence));
            }
            if (manifest.get("dependencies") instanceof TomlTable dependencies) {
                readDependencies(path, dependencies, findings);
            }
        } catch (IOException | IllegalArgumentException invalid) {
            findings.add(finding(path, null, "source_manifest_unreadable", ""));
        }
    }

    private static void readDependencies(String path, TomlTable dependencies, List<SourceScanner.Finding> findings) {
        for (String owner : dependencies.keySet().stream().sorted().toList()) {
            if (!(dependencies.get(List.of(owner)) instanceof TomlArray records)) {
                continue;
            }
            for (int index = 0; index < records.size() && findings.size() < MAX_FINDINGS - 1; index++) {
                if (!(records.get(index) instanceof TomlTable dependency)) {
                    continue;
                }
                String mod = bounded(dependency.get("modId"));
                if (mod.isEmpty()) {
                    continue;
                }
                String type = bounded(dependency.get("type"));
                Object mandatory = dependency.get("mandatory");
                String code = Boolean.TRUE.equals(mandatory) || type.equals("required") ? "source_dependency_required"
                    : Boolean.FALSE.equals(mandatory) || type.equals("optional") ? "source_dependency_optional"
                    : "source_dependency_declared";
                String constraint = bounded(dependency.get("versionRange"));
                String evidence = bounded(owner) + " → " + mod + (constraint.isEmpty() ? "" : " " + constraint);
                findings.add(finding(path, dependency.inputPositionOf("modId"), code, evidence));
            }
        }
    }

    private static boolean isManifest(String path) {
        String lower = path.toLowerCase(Locale.ROOT);
        return lower.equals("meta-inf/mods.toml") || lower.endsWith("/meta-inf/mods.toml")
            || lower.equals("meta-inf/neoforge.mods.toml") || lower.endsWith("/meta-inf/neoforge.mods.toml");
    }

    static boolean isLicence(String path) {
        String file = path.substring(path.lastIndexOf('/') + 1).toLowerCase(Locale.ROOT);
        int dot = file.indexOf('.');
        String stem = dot < 0 ? file : file.substring(0, dot);
        return LICENCE_NAMES.contains(stem);
    }

    private static String bounded(Object value) {
        if (!(value instanceof String text)) {
            return "";
        }
        var safe = new StringBuilder();
        text.codePoints().filter(code -> !Character.isISOControl(code)).limit(120).forEach(safe::appendCodePoint);
        return safe.toString().strip();
    }

    private static SourceScanner.Finding finding(String path, TomlPosition at, String code, String details) {
        return new SourceScanner.Finding(path, at == null ? 1 : at.line(), at == null ? 1 : at.column(), code, details);
    }

    private SourceMetadata() {}
}
