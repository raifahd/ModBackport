package com.modbackport.analysis;

import com.github.javaparser.ast.CompilationUnit;
import com.github.javaparser.ast.Node;
import com.github.javaparser.ast.body.EnumConstantDeclaration;
import com.github.javaparser.ast.body.Parameter;
import com.github.javaparser.ast.body.TypeDeclaration;
import com.github.javaparser.ast.body.VariableDeclarator;
import com.github.javaparser.ast.expr.Expression;
import com.github.javaparser.ast.expr.FieldAccessExpr;
import com.github.javaparser.ast.expr.MethodCallExpr;
import com.github.javaparser.ast.expr.NameExpr;
import com.github.javaparser.ast.expr.TypePatternExpr;
import com.github.javaparser.ast.type.TypeParameter;
import java.util.ArrayDeque;
import java.util.HashMap;
import java.util.HashSet;
import java.util.Map;
import java.util.Set;

final class StaticReferences {
    static void collect(String file, CompilationUnit source, TargetIndex target, Set<SourceScanner.Finding> findings) {
        var imported = new HashMap<String, String>();
        var shadowed = new HashSet<String>();
        source.findAll(VariableDeclarator.class).forEach(node -> shadowed.add(node.getNameAsString()));
        source.findAll(Parameter.class).forEach(node -> shadowed.add(node.getNameAsString()));
        source.findAll(EnumConstantDeclaration.class).forEach(node -> shadowed.add(node.getNameAsString()));
        source.findAll(TypeDeclaration.class).forEach(node -> shadowed.add(node.getNameAsString()));
        source.findAll(TypeParameter.class).forEach(node -> shadowed.add(node.getNameAsString()));
        source.findAll(TypePatternExpr.class).forEach(node -> shadowed.add(node.getNameAsString()));

        boolean hasStaticWildcard = false;
        for (var declaration : source.getImports()) {
            String name = declaration.getNameAsString();
            String simpleName = declaration.getName().getIdentifier();
            if (declaration.isStatic()) {
                if (declaration.isAsterisk()) {
                    hasStaticWildcard = true;
                    continue;
                }
                String owner = declaration.getName().getQualifier().map(Node::toString).orElse("");
                if (eligible(owner, target) && target.missingStaticImport(owner, simpleName)) {
                    add(file, declaration.getName(), "target_static_import_missing", owner, simpleName, findings);
                }
                shadowed.add(simpleName);
            } else if (!declaration.isAsterisk()) {
                String previous = imported.putIfAbsent(simpleName, name);
                if (previous != null && !previous.equals(name)) {
                    shadowed.add(simpleName);
                }
            }
        }
        // An unknown static wildcard can put a same-named field in scope.
        if (hasStaticWildcard) {
            return;
        }
        for (var call : source.findAll(MethodCallExpr.class)) {
            String owner = call.getScope().map(scope -> resolveOwner(scope, imported, shadowed)).orElse("");
            String name = call.getNameAsString();
            if (eligible(owner, target) && target.missingStaticMethod(owner, name, call.getArguments().size())) {
                add(file, call.getName(), "target_static_method_missing", owner, name, findings);
            }
        }
        for (var field : source.findAll(FieldAccessExpr.class)) {
            String owner = resolveOwner(field.getScope(), imported, shadowed);
            String name = field.getNameAsString();
            if (eligible(owner, target) && target.missingStaticFieldOrType(owner, name)) {
                add(file, field.getName(), "target_static_field_or_type_missing", owner, name, findings);
            }
        }
    }

    private static boolean eligible(String owner, TargetIndex target) {
        return TargetIndex.inScope(owner) && target.hasType(owner);
    }

    private static String resolveOwner(Expression scope, Map<String, String> imported, Set<String> shadowed) {
        String chain = qualifiedName(scope);
        int dot = chain.indexOf('.');
        String first = dot < 0 ? chain : chain.substring(0, dot);
        if (shadowed.contains(first)) {
            return "";
        }
        if (imported.containsKey(first)) {
            return imported.get(first) + (dot < 0 ? "" : chain.substring(dot));
        }
        return chain;
    }

    private static String qualifiedName(Expression expression) {
        var parts = new ArrayDeque<String>();
        while (expression instanceof FieldAccessExpr field) {
            parts.addFirst(field.getNameAsString());
            expression = field.getScope();
        }
        if (!(expression instanceof NameExpr root)) {
            return "";
        }
        parts.addFirst(root.getNameAsString());
        return String.join(".", parts);
    }

    private static void add(
        String file, Node node, String code, String owner, String name, Set<SourceScanner.Finding> findings
    ) {
        node.getBegin().ifPresent(position -> findings.add(
            new SourceScanner.Finding(file, position.line, position.column, code, owner + "." + name)
        ));
    }

    private StaticReferences() {}
}
