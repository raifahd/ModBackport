package com.modbackport.analysis;

import static java.nio.file.LinkOption.NOFOLLOW_LINKS;

import com.github.javaparser.JavaParser;
import com.github.javaparser.ParserConfiguration;
import com.github.javaparser.ast.CompilationUnit;
import com.github.javaparser.ast.Node;
import com.github.javaparser.ast.expr.AnnotationExpr;
import com.github.javaparser.ast.type.ClassOrInterfaceType;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashSet;
import java.util.List;
import java.util.Set;

final class SourceScanner {
    private static final int MAX_FILES = 3000;
    private static final int MAX_FILE_BYTES = 1024 * 1024;
    private static final long MAX_TOTAL_BYTES = 32L * MAX_FILE_BYTES;
    private static final int MAX_FINDINGS = 1000;

    record Finding(String file, int line, int column, String code, String symbol) {}

    record Report(
        int schemaVersion,
        String minecraft,
        String forge,
        String mappings,
        int parsedFiles,
        int unparsedFiles,
        int findingCount,
        List<Finding> findings,
        List<String> limitations
    ) {}

    private final JavaParser parser = new JavaParser(new ParserConfiguration()
        .setLanguageLevel(ParserConfiguration.LanguageLevel.JAVA_21)
        .setAttributeComments(false));

    Report scan(Path root, TargetIndex target) throws IOException {
        if (!Files.isDirectory(root, NOFOLLOW_LINKS)) {
            throw new IOException("Expected a local source directory.");
        }
        List<Path> sources;
        try (var paths = Files.walk(root)) {
            sources = paths.filter(path -> Files.isRegularFile(path, NOFOLLOW_LINKS))
                .filter(path -> path.toString().endsWith(".java"))
                .limit(MAX_FILES + 1)
                .sorted()
                .toList();
        }
        if (sources.isEmpty() || sources.size() > MAX_FILES) {
            throw new IOException("Supply a source directory with between 1 and " + MAX_FILES + " Java files.");
        }

        var findings = new ArrayList<Finding>();
        int unparsed = 0;
        int findingCount = 0;
        long bytes = 0;
        for (Path source : sources) {
            String filename = root.relativize(source).toString().replace(source.getFileSystem().getSeparator(), "/");
            long size = Files.size(source);
            bytes += size;
            if (bytes > MAX_TOTAL_BYTES) {
                throw new IOException("The Java source files exceed the total size limit.");
            }
            if (size > MAX_FILE_BYTES) {
                unparsed++;
                findingCount++;
                addFinding(findings, new Finding(filename, 1, 1, "source_file_too_large", ""));
                continue;
            }
            var parsed = parser.parse(source);
            if (!parsed.isSuccessful() || parsed.getResult().isEmpty()) {
                unparsed++;
                findingCount++;
                addFinding(findings, new Finding(filename, 1, 1, "source_parse_failed", ""));
                continue;
            }
            var fileFindings = findTypes(filename, parsed.getResult().orElseThrow(), target);
            findingCount += fileFindings.size();
            for (Finding finding : fileFindings) {
                addFinding(findings, finding);
            }
        }
        return new Report(1, "1.17.1", "37.1.1", "official", sources.size() - unparsed, unparsed, findingCount, findings, List.of(
            target.hasMemberData()
                ? "Checks explicit imports, qualified types and selected member references against the supplied target index."
                : "This index only supports type checks. Rebuild it to check methods and fields.",
            target.hasInstanceData()
                ? "Instance references are checked on explicitly typed parameters, casts and direct constructions."
                : "This index does not support instance references. Rebuild it to check them.",
            "Calls are checked by name and argument count. Local variable types, argument types, access rules, wildcard imports and third-party APIs need separate analysis.",
            "Reports missing names under official mappings. Source using other mappings needs remapping first.",
            "Compilation and gameplay were not tested."
        ));
    }

    private static List<Finding> findTypes(String file, CompilationUnit source, TargetIndex target) {
        var findings = new HashSet<Finding>();
        source.getImports().forEach(declaration -> {
            String name = declaration.getNameAsString();
            if (declaration.isStatic() && !declaration.isAsterisk()) {
                name = name.substring(0, Math.max(0, name.lastIndexOf('.')));
            }
            if (declaration.isStatic() || !declaration.isAsterisk()) {
                check(file, declaration.getName(), name, target, findings);
            }
        });
        for (var type : source.findAll(ClassOrInterfaceType.class)) {
            boolean scopeOfAnotherType = type.getParentNode()
                .filter(ClassOrInterfaceType.class::isInstance)
                .map(ClassOrInterfaceType.class::cast)
                .flatMap(ClassOrInterfaceType::getScope)
                .filter(scope -> scope == type)
                .isPresent();
            if (!scopeOfAnotherType) {
                check(file, type, type.getNameWithScope(), target, findings);
            }
        }
        for (var annotation : source.findAll(AnnotationExpr.class)) {
            check(file, annotation.getName(), annotation.getNameAsString(), target, findings);
        }
        MemberReferences.collect(file, source, target, findings);
        return findings.stream().sorted(Comparator.comparingInt(Finding::line)
            .thenComparingInt(Finding::column).thenComparing(Finding::symbol)).toList();
    }

    private static void check(String file, Node node, String name, TargetIndex target, Set<Finding> findings) {
        if (!TargetIndex.inScope(name) || target.hasType(name)) {
            return;
        }
        node.getBegin().ifPresent(position -> findings.add(
            new Finding(file, position.line, position.column, "target_type_missing", name)
        ));
    }

    private static void addFinding(List<Finding> findings, Finding finding) {
        if (findings.size() < MAX_FINDINGS) {
            findings.add(finding);
        }
    }
}
