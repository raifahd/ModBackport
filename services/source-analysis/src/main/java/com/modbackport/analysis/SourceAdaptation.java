package com.modbackport.analysis;

import static java.nio.charset.StandardCharsets.UTF_8;
import static java.nio.file.StandardOpenOption.CREATE_NEW;

import com.github.javaparser.JavaParser;
import com.github.javaparser.ParserConfiguration;
import com.github.javaparser.ast.CompilationUnit;
import com.github.javaparser.ast.body.ClassOrInterfaceDeclaration;
import com.github.javaparser.ast.expr.FieldAccessExpr;
import com.github.javaparser.ast.expr.MethodCallExpr;
import com.github.javaparser.ast.expr.NameExpr;
import com.github.javaparser.ast.expr.SimpleName;
import com.github.javaparser.ast.expr.StringLiteralExpr;
import com.github.javaparser.ast.type.ClassOrInterfaceType;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;
import java.util.zip.ZipOutputStream;

final class SourceAdaptation {
    private static final String RESOURCE_LOCATION = "net.minecraft.resources.ResourceLocation";
    private static final long MAX_CONTENT_BYTES = 96L * SourceFiles.MAX_FILE_BYTES;
    private static final int MAX_CHANGES = 1000;

    record Change(String file, int line, String method) {}
    record Result(List<Change> changes) {}
    private record Edit(int start, int end, String replacement, Change change) {}

    private final JavaParser parser = new JavaParser(new ParserConfiguration()
        .setLanguageLevel(ParserConfiguration.LanguageLevel.JAVA_21).setAttributeComments(false).setTabSize(1));

    Result adapt(Path input, Path output) throws IOException {
        var changes = new ArrayList<Change>();
        if (!Files.isRegularFile(input)) {
            throw new IOException("Expected a source ZIP.");
        }
        try (var checked = SourceFiles.open(input); var original = new ZipFile(input.toFile())) {
            try (var archive = new ZipOutputStream(Files.newOutputStream(output, CREATE_NEW))) {
                long total = 0;
                for (var entries = original.entries(); entries.hasMoreElements();) {
                    var entry = entries.nextElement();
                    long size = entry.getSize();
                    if (size < 0 || size > MAX_CONTENT_BYTES - total) {
                        throw new IOException("The source ZIP exceeds the expanded size limit.");
                    }
                    byte[] bytes;
                    try (var stream = original.getInputStream(entry)) {
                        bytes = stream.readNBytes(Math.toIntExact(size) + 1);
                    }
                    if (bytes.length != size) {
                        throw new IOException("A ZIP entry does not match its declared size.");
                    }
                    if (entry.getName().endsWith(".java") && size <= SourceFiles.MAX_FILE_BYTES) {
                        bytes = adaptJava(entry.getName(), bytes, changes);
                    } else if (ForgeManifestAdaptation.accepts(entry.getName()) && size <= SourceMetadata.MAX_MANIFEST_BYTES) {
                        bytes = ForgeManifestAdaptation.adapt(entry.getName(), bytes, changes);
                        if (changes.size() > MAX_CHANGES) {
                            throw new IOException("The source ZIP exceeds the adaptation change limit.");
                        }
                    }
                    total += bytes.length;
                    if (total > MAX_CONTENT_BYTES) {
                        throw new IOException("The adapted ZIP exceeds the expanded size limit.");
                    }
                    archive.putNextEntry(new ZipEntry(entry.getName()));
                    archive.write(bytes);
                    archive.closeEntry();
                }
            }
        }
        if (Files.size(output) > SourceFiles.MAX_INPUT_BYTES) {
            throw new IOException("The adapted ZIP exceeds 32 MiB.");
        }
        return new Result(List.copyOf(changes));
    }

    private byte[] adaptJava(String file, byte[] original, List<Change> changes) throws IOException {
        String text;
        try {
            text = UTF_8.newDecoder().decode(java.nio.ByteBuffer.wrap(original)).toString();
        } catch (java.nio.charset.CharacterCodingException malformed) {
            return original;
        }
        // Unicode escapes are processed before Java lexing and can change how source positions map to bytes.
        if (text.contains("\\u")) {
            return original;
        }
        var parsed = parser.parse(text);
        if (!parsed.isSuccessful() || parsed.getResult().isEmpty()) {
            return original;
        }
        CompilationUnit unit = parsed.getResult().orElseThrow();
        var lines = new ArrayList<Integer>();
        lines.add(0);
        for (int i = 0; i < text.length(); i++) {
            if (text.charAt(i) == '\n' || (text.charAt(i) == '\r' && (i + 1 == text.length() || text.charAt(i + 1) != '\n'))) {
                lines.add(i + 1);
            }
        }
        boolean importsType = unit.getImports().stream().anyMatch(item ->
            !item.isAsterisk() && !item.isStatic() && item.getNameAsString().equals(RESOURCE_LOCATION));
        boolean inheritedNames = unit.findAll(ClassOrInterfaceDeclaration.class).stream().anyMatch(type ->
            !type.getExtendedTypes().isEmpty() || !type.getImplementedTypes().isEmpty());
        boolean simpleNameShadowed = declares(unit, "ResourceLocation");
        boolean qualifierShadowed = declares(unit, "net");
        var edits = new ArrayList<Edit>();
        for (var call : unit.findAll(MethodCallExpr.class)) {
            String scope = call.getScope().map(Object::toString).orElse("");
            boolean matched = (scope.equals(RESOURCE_LOCATION) && !qualifierShadowed)
                || (scope.equals("ResourceLocation") && importsType && !simpleNameShadowed);
            if (!matched || inheritedNames || call.getTypeArguments().isPresent() || !supported(call)) {
                continue;
            }
            var range = call.getRange().orElseThrow();
            int start = lines.get(range.begin.line - 1) + range.begin.column - 1;
            int end = lines.get(range.end.line - 1) + range.end.column;
            // Leave comments, unusual token spellings and ambiguous source positions for review.
            String name = call.getNameAsString();
            String arguments = String.join(", ", call.getArguments().stream().map(Object::toString).toList());
            if (start >= end || end > text.length() || !text.substring(start, end).equals(scope + "." + name + "(" + arguments + ")")) {
                continue;
            }
            String prefix = name.equals("withDefaultNamespace") ? "\"minecraft\", " : "";
            if (changes.size() + edits.size() == MAX_CHANGES) {
                throw new IOException("The source ZIP exceeds the adaptation change limit.");
            }
            edits.add(new Edit(start, end, "new " + scope + "(" + prefix + arguments + ")", new Change(file, range.begin.line, name)));
        }
        if (edits.isEmpty()) {
            return original;
        }
        edits.sort(Comparator.comparingInt(Edit::start).reversed());
        var result = new StringBuilder(text);
        for (Edit edit : edits) {
            result.replace(edit.start(), edit.end(), edit.replacement());
            changes.add(edit.change());
        }
        return result.toString().getBytes(UTF_8);
    }

    private static boolean declares(CompilationUnit unit, String name) {
        return unit.findAll(SimpleName.class).stream().anyMatch(id -> id.asString().equals(name)
            && id.getParentNode().filter(node -> !(node instanceof MethodCallExpr)
                && !(node instanceof NameExpr) && !(node instanceof FieldAccessExpr)
                && !(node instanceof ClassOrInterfaceType)).isPresent());
    }

    private static boolean supported(MethodCallExpr call) {
        int arity = switch (call.getNameAsString()) {
            case "parse", "withDefaultNamespace" -> 1;
            case "fromNamespaceAndPath" -> 2;
            default -> 0;
        };
        return arity > 0 && call.getArguments().size() == arity
            && call.getArguments().stream().allMatch(StringLiteralExpr.class::isInstance);
    }
}
