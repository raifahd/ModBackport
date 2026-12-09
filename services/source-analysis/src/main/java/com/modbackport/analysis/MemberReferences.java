package com.modbackport.analysis;

import com.github.javaparser.ast.CompilationUnit;
import com.github.javaparser.ast.Node;
import com.github.javaparser.ast.body.CallableDeclaration;
import com.github.javaparser.ast.body.EnumConstantDeclaration;
import com.github.javaparser.ast.body.Parameter;
import com.github.javaparser.ast.body.TypeDeclaration;
import com.github.javaparser.ast.body.VariableDeclarator;
import com.github.javaparser.ast.expr.CastExpr;
import com.github.javaparser.ast.expr.EnclosedExpr;
import com.github.javaparser.ast.expr.Expression;
import com.github.javaparser.ast.expr.FieldAccessExpr;
import com.github.javaparser.ast.expr.LambdaExpr;
import com.github.javaparser.ast.expr.MethodCallExpr;
import com.github.javaparser.ast.expr.NameExpr;
import com.github.javaparser.ast.expr.ObjectCreationExpr;
import com.github.javaparser.ast.expr.TypePatternExpr;
import com.github.javaparser.ast.type.Type;
import com.github.javaparser.ast.type.TypeParameter;
import java.util.ArrayDeque;
import java.util.HashMap;
import java.util.HashSet;
import java.util.Map;
import java.util.Set;

final class MemberReferences {
    static void collect(String file, CompilationUnit source, TargetIndex target, Set<SourceScanner.Finding> findings) {
        var imported = new HashMap<String, String>();
        var shadowed = new HashSet<String>();
        var localTypes = new HashSet<String>();
        source.findAll(TypeDeclaration.class).forEach(node -> localTypes.add(node.getNameAsString()));
        source.findAll(TypeParameter.class).forEach(node -> localTypes.add(node.getNameAsString()));
        shadowed.addAll(localTypes);
        source.findAll(VariableDeclarator.class).forEach(node -> shadowed.add(node.getNameAsString()));
        source.findAll(Parameter.class).forEach(node -> shadowed.add(node.getNameAsString()));
        source.findAll(EnumConstantDeclaration.class).forEach(node -> shadowed.add(node.getNameAsString()));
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
                    localTypes.add(simpleName);
                }
            }
        }
        boolean checkStaticScopes = !hasStaticWildcard;
        for (var call : source.findAll(MethodCallExpr.class)) {
            call.getScope().ifPresent(scope -> {
                String name = call.getNameAsString();
                int arity = call.getArguments().size();
                String instance = instanceOwner(scope, imported, localTypes);
                if (eligible(instance, target) && target.missingInstanceMethod(instance, name, arity)) {
                    add(file, call.getName(), "target_instance_method_missing", instance, name, findings);
                }
                // A static wildcard can put a same-named field in scope.
                String owner = checkStaticScopes ? resolveOwner(scope, imported, shadowed) : "";
                if (eligible(owner, target) && target.missingStaticMethod(owner, name, arity)) {
                    add(file, call.getName(), "target_static_method_missing", owner, name, findings);
                }
            });
        }
        for (var field : source.findAll(FieldAccessExpr.class)) {
            String name = field.getNameAsString();
            String instance = instanceOwner(field.getScope(), imported, localTypes);
            if (eligible(instance, target) && target.missingInstanceField(instance, name)) {
                add(file, field.getName(), "target_instance_field_missing", instance, name, findings);
            }
            String owner = hasStaticWildcard ? "" : resolveOwner(field.getScope(), imported, shadowed);
            if (eligible(owner, target) && target.missingStaticFieldOrType(owner, name)) {
                add(file, field.getName(), "target_static_field_or_type_missing", owner, name, findings);
            }
        }
    }

    private static String instanceOwner(Expression scope, Map<String, String> imported, Set<String> localTypes) {
        while (scope instanceof EnclosedExpr enclosed) {
            scope = enclosed.getInner();
        }
        if (scope instanceof CastExpr cast) {
            return resolveType(cast.getType(), imported, localTypes);
        }
        if (scope instanceof ObjectCreationExpr creation && creation.getScope().isEmpty()
                && creation.getAnonymousClassBody().isEmpty()) {
            return resolveType(creation.getType(), imported, localTypes);
        }
        if (scope instanceof NameExpr name) {
            return parameterOwner(name, imported, localTypes);
        }
        return "";
    }

    private static String parameterOwner(NameExpr name, Map<String, String> imported, Set<String> localTypes) {
        String identifier = name.getNameAsString();
        for (Node parent = name.getParentNode().orElse(null); parent != null; parent = parent.getParentNode().orElse(null)) {
            if (parent instanceof LambdaExpr || parent instanceof TypeDeclaration<?> || parent instanceof ObjectCreationExpr) {
                return "";
            }
            if (parent instanceof CallableDeclaration<?> callable) {
                return callable.getParameterByName(identifier).filter(parameter -> !parameter.isVarArgs())
                    .map(parameter -> resolveType(parameter.getType(), imported, localTypes)).orElse("");
            }
        }
        return "";
    }

    private static String resolveType(Type type, Map<String, String> imported, Set<String> localTypes) {
        return type.isClassOrInterfaceType()
            ? expandName(type.asClassOrInterfaceType().getNameWithScope(), imported, localTypes)
            : "";
    }

    private static boolean eligible(String owner, TargetIndex target) {
        return TargetIndex.inScope(owner) && target.hasType(owner);
    }

    private static String resolveOwner(Expression scope, Map<String, String> imported, Set<String> shadowed) {
        return expandName(qualifiedName(scope), imported, shadowed);
    }

    private static String expandName(String chain, Map<String, String> imported, Set<String> shadowed) {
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

    private MemberReferences() {}
}
