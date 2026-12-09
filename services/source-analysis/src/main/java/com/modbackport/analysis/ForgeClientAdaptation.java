package com.modbackport.analysis;

import com.github.javaparser.Position;
import com.github.javaparser.ast.CompilationUnit;
import com.github.javaparser.ast.Node;
import com.github.javaparser.ast.body.MethodDeclaration;
import com.github.javaparser.ast.body.Parameter;
import com.github.javaparser.ast.body.TypeDeclaration;
import com.github.javaparser.ast.expr.MethodCallExpr;
import com.github.javaparser.ast.expr.NameExpr;
import com.github.javaparser.ast.expr.ObjectCreationExpr;
import com.github.javaparser.ast.expr.VariableDeclarationExpr;
import com.github.javaparser.ast.type.ClassOrInterfaceType;
import java.util.ArrayList;
import java.util.List;
import java.util.function.ToIntFunction;

final class ForgeClientAdaptation {
    private static final String EVENT = "RegisterKeyMappingsEvent";
    private static final String MODERN = "net.minecraftforge.client.event." + EVENT;
    private static final String SETUP = "net.minecraftforge.fml.event.lifecycle.FMLClientSetupEvent";
    private static final String REGISTER = "net.minecraftforge.fmlclient.registry.ClientRegistry.registerKeyBinding";

    private ForgeClientAdaptation() {}

    static void collect(String file, CompilationUnit unit, String text, ToIntFunction<Position> offset,
            List<SourceAdaptation.Edit> edits) {
        var imported = unit.getImports().stream().filter(item -> !item.isStatic() && !item.isAsterisk()
            && item.getNameAsString().equals(MODERN)).findFirst();
        var types = unit.findAll(ClassOrInterfaceType.class).stream().filter(type -> {
            String name = type.getNameWithScope();
            return name.equals(MODERN) || imported.isPresent() && name.equals(EVENT);
        }).toList();
        if (types.isEmpty()) {
            return;
        }
        if (imported.isPresent() && unit.findAll(TypeDeclaration.class).stream().anyMatch(type -> type.getNameAsString().equals(EVENT))) {
            return;
        }
        var proposed = new ArrayList<SourceAdaptation.Edit>();
        for (var type : types) {
            if (!adaptHandler(file, type, text, offset, proposed)) {
                return;
            }
        }
        if (imported.isPresent()) {
            var item = imported.orElseThrow();
            var range = item.getRange().orElseThrow();
            int begin = offset.applyAsInt(range.begin);
            int end = offset.applyAsInt(range.end) + 1;
            // Keep comments and whitespace on the import line.
            if (!text.substring(begin, end).equals("import " + MODERN + ";")) {
                return;
            }
            proposed.add(new SourceAdaptation.Edit(begin, end, "", null));
        }
        edits.addAll(proposed);
    }

    private static boolean adaptHandler(String file, ClassOrInterfaceType type, String text,
            ToIntFunction<Position> offset, List<SourceAdaptation.Edit> edits) {
        Node parent = type.getParentNode().orElse(null);
        if (!(parent instanceof Parameter parameter) || parameter.isVarArgs() || parameter.getType() != type
                || !(parameter.getParentNode().orElse(null) instanceof MethodDeclaration method)
                || !method.getType().isVoidType() || method.getParameters().size() != 1 || method.getBody().isEmpty()
                || !method.getThrownExceptions().isEmpty()) {
            return false;
        }
        var body = method.getBody().orElseThrow();
        String parameterName = parameter.getNameAsString();
        if (body.findFirst(ObjectCreationExpr.class, creation -> creation.getAnonymousClassBody().isPresent()).isPresent()
                || body.findFirst(VariableDeclarationExpr.class, declaration -> declaration.getVariables().stream()
                    .anyMatch(variable -> variable.getNameAsString().equals(parameterName))).isPresent()) {
            return false;
        }
        var references = body.findAll(NameExpr.class, name -> name.getNameAsString().equals(parameterName));
        if (references.isEmpty()) {
            return false;
        }
        String opening = parameterName + ".register(";
        for (var name : references) {
            if (!(name.getParentNode().orElse(null) instanceof MethodCallExpr call)
                    || call.getScope().orElse(null) != name || !call.getNameAsString().equals("register")
                    || call.getArguments().size() != 1 || call.getTypeArguments().isPresent()) {
                return false;
            }
            int start = offset.applyAsInt(call.getBegin().orElseThrow());
            if (!text.startsWith(opening, start)) {
                return false;
            }
            edits.add(new SourceAdaptation.Edit(start, start + opening.length(), REGISTER + "(", null));
        }
        var typeRange = type.getRange().orElseThrow();
        int start = offset.applyAsInt(typeRange.begin);
        int end = offset.applyAsInt(typeRange.end) + 1;
        if (!text.substring(start, end).equals(type.getNameWithScope())) {
            return false;
        }
        var bodyRange = body.getRange().orElseThrow();
        int open = offset.applyAsInt(bodyRange.begin);
        int close = offset.applyAsInt(bodyRange.end);
        edits.add(new SourceAdaptation.Edit(start, end, SETUP,
            new SourceAdaptation.Change(file, typeRange.begin.line, "registerKeyMappings")));
        edits.add(new SourceAdaptation.Edit(open, open + 1, "{ " + parameterName + ".enqueueWork(() -> {", null));
        edits.add(new SourceAdaptation.Edit(close, close + 1, "}); }", null));
        return true;
    }
}
