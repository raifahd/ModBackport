package com.modbackport.analysis;

import static java.nio.charset.StandardCharsets.UTF_8;

import com.github.javaparser.JavaParser;
import com.github.javaparser.ParserConfiguration;
import com.github.javaparser.ast.CompilationUnit;
import com.github.javaparser.ast.Node;
import com.github.javaparser.ast.expr.AnnotationExpr;
import com.github.javaparser.ast.type.ClassOrInterfaceType;
import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashSet;
import java.util.List;
import java.util.Set;

final class SourceScanner {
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
        List<String> limitations,
        List<SourceMetadata.Declaration> declarations
    ) {}

    private final JavaParser parser = new JavaParser(new ParserConfiguration()
        .setLanguageLevel(ParserConfiguration.LanguageLevel.JAVA_21)
        .setAttributeComments(false));

    Report scan(Path input, TargetIndex target) throws IOException {
        try (var sources = SourceFiles.open(input)) {
            return scan(sources.files(), target, SourceMetadata.inspect(sources.metadata()));
        }
    }

    private Report scan(List<SourceFiles.Entry> sources, TargetIndex target, SourceMetadata.Evidence metadata) throws IOException {
        var findings = new ArrayList<>(metadata.findings());
        int unparsed = 0;
        int findingCount = metadata.findings().size();
        for (var source : sources) {
            String filename = source.path();
            if (source.size() > SourceFiles.MAX_FILE_BYTES) {
                unparsed++;
                findingCount++;
                addFinding(findings, new Finding(filename, 1, 1, "source_file_too_large", ""));
                continue;
            }
            var parsed = parser.parse(new ByteArrayInputStream(source.read(SourceFiles.MAX_FILE_BYTES)), UTF_8);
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
                ? "Instance references are checked on supported local variables, parameters, casts and direct constructions."
                : "This index does not support instance references. Rebuild it to check them.",
            "Calls are checked by name and argument count. Unresolved receiver types, argument types, access rules, wildcard imports and third-party APIs need separate analysis.",
            "Reports missing names under official mappings. Source using other mappings needs remapping first.",
            "Dependency and licence evidence comes from source manifests and file names. Dependencies were not resolved, and permission to modify or redistribute was not verified.",
            "Compilation and gameplay were not tested."
        ), metadata.declarations());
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
