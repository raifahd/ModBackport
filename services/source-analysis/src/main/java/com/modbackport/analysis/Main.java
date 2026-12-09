package com.modbackport.analysis;

import com.google.gson.GsonBuilder;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Map;

public final class Main {
    private static final int WORKER_OUTPUT_LIMIT = 1024 * 1024;

    private static void scanStdin(Path index) throws IOException {
        TargetIndex target = TargetIndex.read(index);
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
            SourceScanner.Report report;
            try {
                report = new SourceScanner().scan(zip, target);
            } catch (IOException | IllegalArgumentException invalid) {
                System.out.println("{\"invalid\":\"invalid_source_archive\"}");
                return;
            }
            printWorkerReport(report);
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
                report.unparsedFiles(), report.findingCount(), report.findings().subList(0, samples), report.limitations()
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
        if (args.length == 2 && args[0].equals("scan-stdin")) {
            try {
                scanStdin(Path.of(args[1]));
            } catch (IOException | IllegalArgumentException failure) {
                System.err.println("The source worker could not load its inputs.");
                System.exit(1);
            }
            return;
        }
        if (args.length != 3 || (!args[0].equals("index") && !args[0].equals("scan"))) {
            System.err.println("Usage: source-analysis index <classpath-file> <type-index>");
            System.err.println("       source-analysis scan <type-index> <source-directory-or-zip>");
            System.exit(2);
        }
        try {
            if (args[0].equals("index")) {
                TargetIndex.build(Path.of(args[1]), Path.of(args[2]));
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
