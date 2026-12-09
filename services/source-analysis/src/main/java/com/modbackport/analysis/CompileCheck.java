package com.modbackport.analysis;

import static java.nio.charset.StandardCharsets.UTF_8;

import java.io.IOException;
import java.io.OutputStream;
import java.io.Writer;
import java.net.URI;
import java.net.URISyntaxException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.TreeSet;
import java.util.regex.Pattern;
import javax.tools.Diagnostic;
import javax.tools.DiagnosticListener;
import javax.tools.ForwardingJavaFileManager;
import javax.tools.JavaFileManager;
import javax.tools.JavaFileObject;
import javax.tools.SimpleJavaFileObject;
import javax.tools.StandardLocation;
import javax.tools.ToolProvider;

final class CompileCheck {
    // Leave room for diagnostics without exceeding the worker response limit.
    private static final int MAX_DIAGNOSTICS = 100;
    private static final Pattern MAIN_SOURCE = Pattern.compile("(^|/)src/main/java/");
    private static final Pattern TEST_SOURCE = Pattern.compile("(^|/)src/test/java/");

    record Message(String file, long line, long column, String severity, String message) {}

    record Result(String status, String detail, int files, int errors, List<Message> diagnostics) {}

    private record Selection(List<SourceFiles.Entry> files, String skipReason) {}

    static Result run(Path classpathFile, Path input) throws IOException {
        return run(trustedClasspath(classpathFile), input);
    }

    static Result run(List<Path> classpath, Path input) throws IOException {
        var compiler = ToolProvider.getSystemJavaCompiler();
        if (compiler == null) {
            throw new IOException("A JDK is required for the compile check.");
        }
        try (var sources = SourceFiles.open(input)) {
            var selected = select(sources.files());
            if (selected.skipReason != null) {
                return new Result("not_run", selected.skipReason, 0, 0, List.of());
            }
            if (selected.files.stream().anyMatch(file -> file.size() > SourceFiles.MAX_FILE_BYTES)) {
                return new Result("not_run", "A selected Java file exceeds the per-file limit.", 0, 0, List.of());
            }
            var inputFiles = new ArrayList<JavaFileObject>();
            for (var file : selected.files) {
                inputFiles.add(new SourceObject(file.path(), new String(file.read(SourceFiles.MAX_FILE_BYTES), UTF_8)));
            }
            var diagnostics = new BoundedDiagnostics();
            try (var standard = compiler.getStandardFileManager(diagnostics, Locale.ROOT, UTF_8)) {
                standard.setLocationFromPaths(StandardLocation.CLASS_PATH, classpath);
                standard.setLocationFromPaths(StandardLocation.SOURCE_PATH, List.of());
                standard.setLocationFromPaths(StandardLocation.ANNOTATION_PROCESSOR_PATH, List.of());
                var output = new DiscardedOutput(standard);
                var task = compiler.getTask(Writer.nullWriter(), output, diagnostics,
                    List.of("--release", "16", "-proc:none", "-implicit:none"), null, inputFiles);
                boolean success = Boolean.TRUE.equals(task.call());
                return new Result(success ? "passed" : "failed",
                    success ? "The selected Java files compiled against the trusted Forge classpath."
                        : "The selected Java files did not compile against the trusted Forge classpath.",
                    inputFiles.size(), diagnostics.errors, diagnostics.messages);
            }
        }
    }

    static List<Path> trustedClasspath(Path classpathFile) throws IOException {
        var classpath = new ArrayList<Path>();
        boolean targetFound = false;
        for (String line : Files.readAllLines(classpathFile, UTF_8)) {
            if (line.isBlank()) {
                continue;
            }
            Path file = Path.of(line);
            if (!file.isAbsolute() || !Files.isRegularFile(file) || !line.endsWith(".jar")) {
                throw new IOException("The trusted compiler classpath contains a missing or unsupported entry.");
            }
            classpath.add(file);
            targetFound |= file.getFileName().toString().equals(TargetIndex.MAPPED_FORGE);
        }
        if (!targetFound) {
            throw new IOException("The trusted compiler classpath does not include the Forge 1.17.1 development archive.");
        }
        return classpath;
    }

    private static Selection select(List<SourceFiles.Entry> files) {
        var roots = new TreeSet<String>();
        for (var file : files) {
            var matcher = MAIN_SOURCE.matcher(file.path());
            if (matcher.find()) {
                roots.add(file.path().substring(0, matcher.end()));
            }
        }
        if (roots.size() > 1) {
            return new Selection(List.of(), "Several main Java source directories were found. Check one module at a time.");
        }
        if (roots.size() == 1) {
            return new Selection(files.stream().filter(file -> file.path().startsWith(roots.first())).toList(), null);
        }
        var withoutTests = files.stream().filter(file -> !TEST_SOURCE.matcher(file.path()).find()).toList();
        if (withoutTests.isEmpty()) {
            return new Selection(List.of(), "The ZIP only contains test Java files.");
        }
        return new Selection(withoutTests, null);
    }

    private static URI uri(String scheme, String path) {
        try {
            return new URI(scheme, null, "/" + path, null);
        } catch (URISyntaxException invalid) {
            throw new IllegalArgumentException("Invalid Java source path.", invalid);
        }
    }

    private static final class SourceObject extends SimpleJavaFileObject {
        private final String path;
        private final String text;

        SourceObject(String path, String text) {
            super(uri("source", path), Kind.SOURCE);
            this.path = path;
            this.text = text;
        }

        @Override
        public String getName() {
            return path;
        }

        @Override
        public CharSequence getCharContent(boolean ignoreEncodingErrors) {
            return text;
        }
    }

    private static final class DiscardedOutput extends ForwardingJavaFileManager<JavaFileManager> {
        DiscardedOutput(JavaFileManager delegate) {
            super(delegate);
        }

        @Override
        public JavaFileObject getJavaFileForOutput(
            Location location, String className, JavaFileObject.Kind kind, javax.tools.FileObject sibling
        ) {
            return new SimpleJavaFileObject(uri("compiled", className.replace('.', '/') + kind.extension), kind) {
                @Override
                public OutputStream openOutputStream() {
                    return OutputStream.nullOutputStream();
                }
            };
        }
    }

    private static final class BoundedDiagnostics implements DiagnosticListener<JavaFileObject> {
        private final List<Message> messages = new ArrayList<>();
        private int errors;

        @Override
        public void report(Diagnostic<? extends JavaFileObject> value) {
            if (value.getKind() == Diagnostic.Kind.ERROR) {
                errors++;
            }
            if (messages.size() == MAX_DIAGNOSTICS) {
                return;
            }
            String file = value.getSource() instanceof SourceObject source ? source.path : "";
            String text = value.getMessage(Locale.ROOT);
            var bounded = new StringBuilder();
            text.codePoints().filter(code -> !Character.isISOControl(code) || code == '\n').limit(500)
                .forEach(bounded::appendCodePoint);
            messages.add(new Message(file, value.getLineNumber(), value.getColumnNumber(),
                value.getKind().name().toLowerCase(Locale.ROOT), bounded.toString()));
        }
    }

    private CompileCheck() {}
}
