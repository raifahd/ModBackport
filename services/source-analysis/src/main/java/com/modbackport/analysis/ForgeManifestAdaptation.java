package com.modbackport.analysis;

import static java.nio.charset.StandardCharsets.UTF_8;

import java.nio.ByteBuffer;
import java.nio.charset.CharacterCodingException;
import java.util.List;
import java.util.regex.Pattern;
import org.tomlj.Toml;
import org.tomlj.TomlArray;
import org.tomlj.TomlTable;

final class ForgeManifestAdaptation {
    private static final String MANIFEST = "src/main/resources/META-INF/mods.toml";
    private static final String VERSION = "[0-9]{1,8}(?:\\.[0-9]{1,8}){0,3}";
    private static final Pattern EXACT = Pattern.compile("\\[ *(" + VERSION + ") *\\]");
    private static final Pattern INTERVAL = Pattern.compile("([\\[(]) *(" + VERSION + ") *, *(" + VERSION + ")? *([\\])])");
    private static final Pattern ASSIGNMENT = Pattern.compile("[ \\t]*(loaderVersion|versionRange)[ \\t]*=[ \\t]*"
        + "(['\"])([^'\"\\r\\n]+)\\2[ \\t]*(?:#[^\\r\\n]*)?(?:\\r\\n|\\n|\\r)?");

    private ForgeManifestAdaptation() {}

    static boolean accepts(String file) {
        return file.equals(MANIFEST) || file.endsWith("/" + MANIFEST);
    }

    static byte[] adapt(String file, byte[] original, List<SourceAdaptation.Change> changes) {
        String text;
        try {
            text = UTF_8.newDecoder().decode(ByteBuffer.wrap(original)).toString();
        } catch (CharacterCodingException malformed) {
            return original;
        }
        var manifest = Toml.parse(text);
        if (manifest.hasErrors() || !"javafml".equals(manifest.get("modLoader"))
                || !(manifest.get("mods") instanceof TomlArray mods) || mods.isEmpty()) {
            return original;
        }
        TomlTable dependencies = manifest.get("dependencies") instanceof TomlTable table ? table : null;
        if (SourceMetadata.usesNeoForge(dependencies)) {
            return original;
        }

        String[] lines = text.split("(?<=\\n)|(?<=\\r)(?!\\n)", -1);
        int previous = changes.size();
        replace(file, lines, manifest, "loaderVersion", "targetJavaFml", "37", changes);
        if (dependencies != null) {
            for (String owner : dependencies.keySet()) {
                if (!(dependencies.get(List.of(owner)) instanceof TomlArray records)) {
                    continue;
                }
                for (int index = 0; index < records.size(); index++) {
                    if (!(records.get(index) instanceof TomlTable record) || !Boolean.TRUE.equals(record.get("mandatory"))) {
                        continue;
                    }
                    Object id = record.get("modId");
                    if ("minecraft".equals(id)) {
                        replace(file, lines, record, "versionRange", "targetMinecraft", "1.17.1", changes);
                    } else if ("forge".equals(id)) {
                        replace(file, lines, record, "versionRange", "targetForge", "37.1.1", changes);
                    }
                }
            }
        }
        return changes.size() == previous ? original : String.join("", lines).getBytes(UTF_8);
    }

    private static void replace(String file, String[] lines, TomlTable table, String key, String method, String target,
            List<SourceAdaptation.Change> changes) {
        if (!(table.get(key) instanceof String range) || !requiresNewerVersion(range, target)) {
            return;
        }
        int index = table.inputPositionOf(key).line() - 1;
        var assignment = ASSIGNMENT.matcher(lines[index]);
        if (!assignment.matches() || !assignment.group(1).equals(key) || !assignment.group(3).equals(range)) {
            return;
        }
        lines[index] = lines[index].substring(0, assignment.start(3)) + "[" + target + "]"
            + lines[index].substring(assignment.end(3));
        changes.add(new SourceAdaptation.Change(file, index + 1, method));
    }

    private static boolean requiresNewerVersion(String range, String target) {
        var exact = EXACT.matcher(range);
        if (exact.matches()) {
            return compare(exact.group(1), target) > 0;
        }
        var interval = INTERVAL.matcher(range);
        if (!interval.matches() || compare(interval.group(2), target) <= 0) {
            return false;
        }
        String upper = interval.group(3);
        if (upper == null) {
            return interval.group(4).equals(")");
        }
        int order = compare(interval.group(2), upper);
        return order < 0 || order == 0 && interval.group(1).equals("[") && interval.group(4).equals("]");
    }

    private static int compare(String first, String second) {
        String[] left = first.split("\\.");
        String[] right = second.split("\\.");
        for (int index = 0; index < Math.max(left.length, right.length); index++) {
            int difference = Integer.compare(index < left.length ? Integer.parseInt(left[index]) : 0,
                index < right.length ? Integer.parseInt(right[index]) : 0);
            if (difference != 0) {
                return difference;
            }
        }
        return 0;
    }
}
