package com.modbackport.analysis;

import com.google.gson.GsonBuilder;
import java.io.DataOutputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.attribute.PosixFilePermissions;
import java.util.Map;

public final class Main {
    private static final int WORKER_OUTPUT_LIMIT = 1024 * 1024;

    @FunctionalInterface
    private interface SourceAction {
        void run(Path zip) throws IOException;
    }

    private static void processStdin(SourceAction action) throws IOException {
        Path spool = Files.createTempDirectory("modbackport-source-");
        Path zip = spool.resolve("source.zip");
        try {
            try (var output = Files.newOutputStream(zip)) {
                byte[] buffer = new byte[65536];
                long remaining = SourceFiles.MAX_INPUT_BYTES;
                for (int count; (count = System.in.read(buffer)) != -1;) {
                    remaining -= count;
                    if (remaining < 0) {
                        System.out.println("{\"invalid\":\"archive_size_limit\"}");
                        return;
                    }
                    output.write(buffer, 0, count);
                }
            }
            try {
                action.run(zip);
            } catch (IOException | IllegalArgumentException invalid) {
                System.out.println("{\"invalid\":\"invalid_source_archive\"}");
                return;
            }
        } finally {
            Files.deleteIfExists(zip);
            Files.deleteIfExists(spool);
        }
    }

    private static void printWorkerReport(SourceScanner.Report report) {
        var gson = new GsonBuilder().disableHtmlEscaping().create();
        int samples = report.findings().size();
        while (true) {
            var bounded = new SourceScanner.Report(
                report.schemaVersion(), report.minecraft(), report.forge(), report.mappings(), report.parsedFiles(),
                report.unparsedFiles(), report.findingCount(), report.findings().subList(0, samples), report.limitations(), report.declarations()
            );
            String json = gson.toJson(Map.of("source_analysis", bounded));
            if (json.getBytes(StandardCharsets.UTF_8).length < WORKER_OUTPUT_LIMIT) {
                System.out.println(json);
                return;
            }
            samples /= 2;
        }
    }

    public static void main(String[] args) {
        if (args.length == 1 && args[0].equals("adapt-stdin")) {
            try {
                processStdin(zip -> {
                    Path revised = zip.resolveSibling("adapted.zip");
                    try {
                        var result = new SourceAdaptation().adapt(zip, revised);
                        byte[] metadata = new GsonBuilder().create().toJson(result).getBytes(StandardCharsets.UTF_8);
                        if (metadata.length > WORKER_OUTPUT_LIMIT) {
                            throw new IOException("The adaptation report exceeds its size limit.");
                        }
                        var output = new DataOutputStream(System.out);
                        output.writeInt(metadata.length);
                        output.write(metadata);
                        if (!result.changes().isEmpty()) {
                            Files.copy(revised, output);
                        }
                        output.flush();
                    } finally {
                        Files.deleteIfExists(revised);
                    }
                });
            } catch (IOException failure) {
                System.err.println("The source adaptation worker could not finish.");
                System.exit(1);
            }
            return;
        }
        if (args.length == 4 && args[0].equals("adapt") && args[1].equals("--authorized")) {
            try {
                Path output = Path.of(args[3]).toAbsolutePath();
                if (Files.exists(output)) {
                    throw new IOException("Choose a new output path.");
                }
                Path temporary = Files.createTempDirectory(output.getParent(), ".modbackport-adapt-");
                Path revised = temporary.resolve("revised.zip");
                try {
                    var result = new SourceAdaptation().adapt(Path.of(args[2]), revised);
                    if (!result.changes().isEmpty()) {
                        if (Files.getFileStore(revised).supportsFileAttributeView("posix")) {
                            Files.setPosixFilePermissions(revised, PosixFilePermissions.fromString("rw-------"));
                        }
                        Files.move(revised, output);
                    }
                    System.out.println(new GsonBuilder().setPrettyPrinting().create().toJson(result));
                } finally {
                    Files.deleteIfExists(revised);
                    Files.deleteIfExists(temporary);
                }
            } catch (IOException | IllegalArgumentException failure) {
                System.err.println("Source adaptation: " + failure.getMessage());
                System.exit(1);
            }
            return;
        }
        if (args.length == 2 && (args[0].equals("scan-stdin") || args[0].equals("compile-stdin"))) {
            try {
                if (args[0].equals("compile-stdin")) {
                    var classpath = CompileCheck.trustedClasspath(Path.of(args[1]));
                    processStdin(zip -> {
                        var result = CompileCheck.run(classpath, zip);
                        System.out.println(new GsonBuilder().disableHtmlEscaping().create().toJson(Map.of("compile_check", result)));
                    });
                } else {
                    TargetIndex target = TargetIndex.read(Path.of(args[1]));
                    processStdin(zip -> printWorkerReport(new SourceScanner().scan(zip, target)));
                }
            } catch (IOException | IllegalArgumentException failure) {
                System.err.println("The source worker could not load its inputs.");
                System.exit(1);
            }
            return;
        }
        if (args.length != 3 || (!args[0].equals("index") && !args[0].equals("scan") && !args[0].equals("compile"))) {
            System.err.println("Usage: source-analysis index <classpath-file> <type-index>");
            System.err.println("       source-analysis scan <type-index> <source-directory-or-zip>");
            System.err.println("       source-analysis compile <classpath-file> <source-directory-or-zip>");
            System.err.println("       source-analysis adapt --authorized <source-zip> <new-source-zip>");
            System.exit(2);
        }
        try {
            if (args[0].equals("index")) {
                TargetIndex.build(Path.of(args[1]), Path.of(args[2]));
            } else if (args[0].equals("compile")) {
                var result = CompileCheck.run(Path.of(args[1]), Path.of(args[2]));
                System.out.println(new GsonBuilder().setPrettyPrinting().create().toJson(result));
            } else {
                var report = new SourceScanner().scan(Path.of(args[2]), TargetIndex.read(Path.of(args[1])));
                System.out.println(new GsonBuilder().setPrettyPrinting().create().toJson(report));
            }
        } catch (IOException | IllegalArgumentException exception) {
            System.err.println("Source analysis: " + exception.getMessage());
            System.exit(1);
        }
    }

    private Main() {}
}
