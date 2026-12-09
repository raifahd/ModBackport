package com.modbackport.analysis;

import com.github.javaparser.ast.Node;
import com.github.javaparser.ast.body.CallableDeclaration;
import com.github.javaparser.ast.body.TypeDeclaration;
import com.github.javaparser.ast.body.VariableDeclarator;
import com.github.javaparser.ast.expr.CastExpr;
import com.github.javaparser.ast.expr.EnclosedExpr;
import com.github.javaparser.ast.expr.LambdaExpr;
import com.github.javaparser.ast.expr.NameExpr;
import com.github.javaparser.ast.expr.ObjectCreationExpr;
import com.github.javaparser.ast.stmt.BlockStmt;
import com.github.javaparser.ast.stmt.CatchClause;
import com.github.javaparser.ast.stmt.ForEachStmt;
import com.github.javaparser.ast.stmt.ForStmt;
import com.github.javaparser.ast.stmt.SwitchEntry;
import com.github.javaparser.ast.stmt.TryStmt;
import com.github.javaparser.ast.type.Type;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.IdentityHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.function.Function;

final class LocalBindings {
    private static final int MAX_ALIAS_DEPTH = 16;

    private final Function<Type, String> qualifiedType;
    private final Set<String> patternNames;
    private final Map<BlockStmt, Map<String, List<VariableDeclarator>>> blocks = new IdentityHashMap<>();

    LocalBindings(Function<Type, String> qualifiedType, Set<String> patternNames) {
        this.qualifiedType = qualifiedType;
        this.patternNames = patternNames;
    }

    String owner(NameExpr name) {
        return owner(name, 0);
    }

    private String owner(NameExpr name, int depth) {
        String identifier = name.getNameAsString();
        if (depth >= MAX_ALIAS_DEPTH || patternNames.contains(identifier)) {
            return "";
        }

        Node child = name;
        for (Node parent = name.getParentNode().orElse(null); parent != null;
                child = parent, parent = parent.getParentNode().orElse(null)) {
            if (parent instanceof BlockStmt block) {
                var declarations = blocks.computeIfAbsent(block, LocalBindings::declarations);
                VariableDeclarator preceding = preceding(declarations.getOrDefault(identifier, List.of()), name);
                if (preceding != null) {
                    return declaredOwner(preceding, name, depth);
                }
            } else if (parent instanceof ForStmt loop) {
                var variables = new ArrayList<VariableDeclarator>();
                for (var expression : loop.getInitialization()) {
                    if (expression.isVariableDeclarationExpr()) {
                        variables.addAll(expression.asVariableDeclarationExpr().getVariables());
                    }
                }
                VariableDeclarator preceding = preceding(variables.stream()
                    .filter(variable -> variable.getNameAsString().equals(identifier)).toList(), name);
                if (preceding != null) {
                    return declaredOwner(preceding, name, depth);
                }
            } else if (parent instanceof ForEachStmt loop && child == loop.getBody()) {
                for (var variable : loop.getVariable().getVariables()) {
                    if (variable.getNameAsString().equals(identifier)) {
                        return qualifiedType.apply(variable.getType());
                    }
                }
            } else if (parent instanceof CatchClause clause && child == clause.getBody()
                    && clause.getParameter().getNameAsString().equals(identifier)) {
                return qualifiedType.apply(clause.getParameter().getType());
            } else if (parent instanceof CallableDeclaration<?> callable) {
                return callable.getParameterByName(identifier)
                    .filter(parameter -> !parameter.isVarArgs())
                    .map(parameter -> qualifiedType.apply(parameter.getType()))
                    .orElse("");
            } else if (parent instanceof LambdaExpr || parent instanceof TypeDeclaration<?>
                    || parent instanceof ObjectCreationExpr || parent instanceof SwitchEntry || parent instanceof TryStmt) {
                // Captures, local classes, switch groups and resources need additional scoping rules.
                return "";
            }
        }
        return "";
    }

    private String declaredOwner(VariableDeclarator variable, NameExpr reference, int depth) {
        if (!variable.getType().isVarType()) {
            return qualifiedType.apply(variable.getType());
        }
        var initializer = variable.getInitializer().orElse(null);
        if (initializer == null || initializer == reference || initializer.isAncestorOf(reference)) {
            return "";
        }
        while (initializer instanceof EnclosedExpr enclosed) {
            initializer = enclosed.getInner();
        }
        if (initializer instanceof ObjectCreationExpr construction && construction.getScope().isEmpty()
                && construction.getAnonymousClassBody().isEmpty()) {
            // Omit generic inference, where an expression type may differ from its constructed type.
            return qualifiedType.apply(construction.getType());
        }
        if (initializer instanceof CastExpr cast) {
            return qualifiedType.apply(cast.getType());
        }
        return initializer instanceof NameExpr alias ? owner(alias, depth + 1) : "";
    }

    private static VariableDeclarator preceding(List<VariableDeclarator> variables, NameExpr use) {
        var position = use.getBegin().orElse(null);
        if (position == null) {
            return null;
        }
        for (int index = variables.size() - 1; index >= 0; index--) {
            var variable = variables.get(index);
            if (variable.getName().getBegin().filter(begin -> begin.isBefore(position)).isPresent()) {
                return variable;
            }
        }
        return null;
    }

    private static Map<String, List<VariableDeclarator>> declarations(BlockStmt block) {
        var declarations = new HashMap<String, List<VariableDeclarator>>();
        for (var statement : block.getStatements()) {
            if (statement.isExpressionStmt()) {
                var expression = statement.asExpressionStmt().getExpression();
                if (expression.isVariableDeclarationExpr()) {
                    for (var variable : expression.asVariableDeclarationExpr().getVariables()) {
                        declarations.computeIfAbsent(variable.getNameAsString(), name -> new ArrayList<>()).add(variable);
                    }
                }
            }
        }
        return declarations;
    }
}
