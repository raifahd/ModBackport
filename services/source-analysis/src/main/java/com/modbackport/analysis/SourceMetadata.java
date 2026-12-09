package com.modbackport.analysis;

import static java.nio.charset.StandardCharsets.UTF_8;

import com.google.gson.JsonElement;
import com.google.gson.JsonParseException;
import com.google.gson.JsonParser;
import java.io.IOException;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.stream.Collectors;
import java.util.stream.StreamSupport;
import org.tomlj.Toml;
import org.tomlj.TomlArray;
import org.tomlj.TomlPosition;
import org.tomlj.TomlTable;

final class SourceMetadata {
    private static final int MAX_MANIFEST_BYTES = 64 * 1024;
    private static final int MAX_MANIFESTS = 16;
    private static final int MAX_FINDINGS = 150;
    private static final Set<String> LICENCE_NAMES = Set.of("license", "licence", "copying");

    record Declaration(String file, int line, int column, String loader, String owner, String id, String constraint, boolean required) {}
    record Evidence(List<SourceScanner.Finding> findings, List<Declaration> declarations) {}

    static boolean accepts(String path) {
        return manifestKind(path) != null || isLicence(path);
    }

    static Evidence inspect(List<SourceFiles.Entry> entries) {
        var evidence = new Evidence(new ArrayList<>(), new ArrayList<>());
        int manifests = 0;
        boolean truncated = false;
        for (var entry : entries) {
            if (atLimit(evidence)) {
                truncated = true;
                break;
            }
            if (isLicence(entry.path())) {
                evidence.findings.add(finding(entry.path(), null, "source_licence_file", ""));
            } else if (++manifests > MAX_MANIFESTS) {
                truncated = true;
            } else {
                readManifest(entry, evidence);
            }
        }
        if (truncated || atLimit(evidence)) {
            evidence.findings.add(finding("", null, "source_metadata_limit", ""));
        }
        return evidence;
    }

    private static void readManifest(SourceFiles.Entry entry, Evidence evidence) {
        String path = entry.path();
        if (entry.size() > MAX_MANIFEST_BYTES) {
            evidence.findings.add(finding(path, null, "source_manifest_unreadable", ""));
            return;
        }
        try {
            String content = new String(entry.read(MAX_MANIFEST_BYTES), UTF_8);
            String kind = manifestKind(path);
            if ("fabric".equals(kind) || "quilt".equals(kind)) {
                readJsonManifest(path, kind, content, evidence);
            } else {
                readTomlManifest(path, kind, content, evidence);
            }
        } catch (IOException | IllegalArgumentException | JsonParseException invalid) {
            evidence.findings.add(finding(path, null, "source_manifest_unreadable", ""));
        }
    }

    private static void readTomlManifest(String path, String kind, String content, Evidence evidence) {
        var manifest = Toml.parse(content);
        if (manifest.hasErrors()) {
            evidence.findings.add(finding(path, manifest.errors().get(0).position(), "source_manifest_unreadable", ""));
            return;
        }
        TomlTable dependencies = manifest.get("dependencies") instanceof TomlTable table ? table : null;
        String loader = "neoforge".equals(kind) || usesNeoForge(dependencies) ? "neoforge" : "forge";
        evidence.findings.add(finding(path, null, "source_loader_detected", loader));
        addLicence(path, manifest.inputPositionOf("license"), bounded(manifest.get("license")), evidence);
        if ("forge".equals(loader) && "javafml".equals(manifest.get("modLoader")) && !atLimit(evidence)) {
            String loaderRange = requirementText(manifest.get("loaderVersion"));
            if (!loaderRange.isEmpty()) {
                addDependency(path, manifest.inputPositionOf("loaderVersion"), loader, "", "javafml", loaderRange, "required", evidence);
            }
        }
        if (dependencies == null) {
            return;
        }
        for (String owner : dependencies.keySet().stream().sorted().toList()) {
            if (!(dependencies.get(List.of(owner)) instanceof TomlArray records)) {
                continue;
            }
            for (int index = 0; index < records.size() && !atLimit(evidence); index++) {
                if (!(records.get(index) instanceof TomlTable dependency)) {
                    continue;
                }
                String type = bounded(dependency.get("type"));
                Object mandatory = dependency.get("mandatory");
                String requirement = Boolean.TRUE.equals(mandatory) ? "required"
                    : Boolean.FALSE.equals(mandatory) ? "optional" : type;
                addDependency(path, dependency.inputPositionOf("modId"), loader, bounded(owner),
                    bounded(dependency.get("modId")), requirementText(dependency.get("versionRange")), requirement, evidence);
            }
        }
    }

    private static boolean usesNeoForge(TomlTable dependencies) {
        if (dependencies == null) {
            return false;
        }
        boolean neo = false;
        for (String owner : dependencies.keySet()) {
            if (!(dependencies.get(List.of(owner)) instanceof TomlArray records)) {
                continue;
            }
            for (int index = 0; index < records.size(); index++) {
                if (records.get(index) instanceof TomlTable record) {
                    if ("forge".equals(record.get("modId"))) {
                        return false;
                    }
                    neo |= "neoforge".equals(record.get("modId"));
                }
            }
        }
        return neo;
    }

    private static void readJsonManifest(String path, String loader, String contents, Evidence evidence) {
        JsonElement parsed = JsonParser.parseString(contents);
        if (!parsed.isJsonObject()) {
            evidence.findings.add(finding(path, null, "source_manifest_unreadable", ""));
            return;
        }
        var root = parsed.getAsJsonObject();
        var quilt = root.get("quilt_loader");
        if ("quilt".equals(loader) && (quilt == null || !quilt.isJsonObject())) {
            evidence.findings.add(finding(path, null, "source_manifest_unreadable", ""));
            return;
        }
        evidence.findings.add(finding(path, null, "source_loader_detected", loader));
        if ("quilt".equals(loader)) {
            return;
        }
        addLicence(path, null, jsonText(root.get("license")), evidence);
        String owner = jsonText(root.get("id"));
        for (String group : List.of("depends", "recommends", "suggests")) {
            var dependencies = root.get(group);
            if (dependencies == null || !dependencies.isJsonObject()) {
                continue;
            }
            for (var dependency : dependencies.getAsJsonObject().entrySet()) {
                if (atLimit(evidence)) {
                    return;
                }
                String requirement = group.equals("depends") ? "required" : "optional";
                addDependency(path, null, loader, owner, bounded(dependency.getKey()), jsonText(dependency.getValue()), requirement, evidence);
            }
        }
    }

    private static void addDependency(String path, TomlPosition at, String loader, String owner,
            String mod, String constraint, String requirement, Evidence evidence) {
        if (mod.isEmpty()) {
            return;
        }
        String code = switch (requirement) {
            case "required" -> "source_dependency_required";
            case "optional" -> "source_dependency_optional";
            default -> "source_dependency_declared";
        };
        String label = owner.isEmpty() ? mod : owner + " → " + mod;
        var finding = finding(path, at, code, label + (constraint.isEmpty() ? "" : " " + constraint));
        evidence.findings.add(finding);
        evidence.declarations.add(new Declaration(path, finding.line(), finding.column(), loader, owner, mod, constraint,
            requirement.equals("required")));
    }

    private static void addLicence(String path, TomlPosition at, String licence, Evidence evidence) {
        if (!licence.isEmpty() && !atLimit(evidence)) {
            evidence.findings.add(finding(path, at, "source_licence_declaration", licence));
        }
    }

    private static boolean atLimit(Evidence evidence) {
        return evidence.findings.size() >= MAX_FINDINGS - 1;
    }

    private static String manifestKind(String path) {
        String lower = path.toLowerCase(Locale.ROOT);
        if (lower.equals("meta-inf/neoforge.mods.toml") || lower.endsWith("/meta-inf/neoforge.mods.toml")) {
            return "neoforge";
        }
        if (lower.equals("meta-inf/mods.toml") || lower.endsWith("/meta-inf/mods.toml")) {
            return "forge";
        }
        if (lower.equals("fabric.mod.json") || lower.endsWith("/fabric.mod.json")) {
            return "fabric";
        }
        return lower.equals("quilt.mod.json") || lower.endsWith("/quilt.mod.json") ? "quilt" : null;
    }

    static boolean isLicence(String path) {
        String file = path.substring(path.lastIndexOf('/') + 1).toLowerCase(Locale.ROOT);
        int dot = file.indexOf('.');
        String stem = dot < 0 ? file : file.substring(0, dot);
        return LICENCE_NAMES.contains(stem);
    }

    private static String jsonText(JsonElement value) {
        if (value == null || value.isJsonNull()) {
            return "";
        }
        if (value.isJsonArray()) {
            return bounded(StreamSupport.stream(value.getAsJsonArray().spliterator(), false).limit(10)
                .filter(item -> item.isJsonPrimitive() && item.getAsJsonPrimitive().isString())
                .map(JsonElement::getAsString).collect(Collectors.joining(" || ")));
        }
        return value.isJsonPrimitive() && value.getAsJsonPrimitive().isString() ? bounded(value.getAsString()) : "";
    }

    private static String requirementText(Object value) {
        if (!(value instanceof String text)) {
            return "";
        }
        if (text.length() > 120 || text.codePoints().anyMatch(Character::isISOControl)) {
            return "(unsupported version declaration)";
        }
        return text.strip();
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
