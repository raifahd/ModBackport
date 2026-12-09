package com.modbackport.analysis;

import com.google.gson.GsonBuilder;
import java.io.IOException;
import java.nio.file.Path;

public final class Main {
    public static void main(String[] args) {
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
