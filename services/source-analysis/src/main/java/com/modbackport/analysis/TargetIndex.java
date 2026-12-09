package com.modbackport.analysis;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Set;
import java.util.TreeSet;
import java.util.jar.JarFile;
import org.objectweb.asm.ClassReader;

final class TargetIndex {
    static final String MAPPED_FORGE = "forge-1.17.1-37.1.1_mapped_official_1.17.1.jar";
    private static final String FORMAT = "modbackport-types-v1 minecraft=1.17.1 forge=37.1.1 mappings=official";
    private static final Set<String> REQUIRED_TYPES = Set.of(
        "net.minecraft.world.level.Level",
        "net.minecraftforge.common.MinecraftForge",
        "net.minecraftforge.fml.common.Mod"
    );

    static boolean inScope(String name) {
        return name.startsWith("net.minecraft.") || name.startsWith("net.minecraftforge.");
    }

    static void build(Path classpathFile, Path output) throws IOException {
        var types = new TreeSet<String>();
        boolean mappedForgeFound = false;
        for (String entry : Files.readAllLines(classpathFile)) {
            if (entry.isBlank() || !entry.endsWith(".jar")) {
                continue;
            }
            Path path = Path.of(entry);
            try (var jar = new JarFile(path.toFile(), false, JarFile.OPEN_READ, Runtime.Version.parse("16"))) {
                if (path.getFileName().toString().equals(MAPPED_FORGE)) {
                    if (jar.getJarEntry("net/minecraft/world/level/Level.class") == null
                            || jar.getJarEntry("net/minecraftforge/common/MinecraftForge.class") == null) {
                        throw new IOException("The mapped Forge archive is missing expected Minecraft or Forge classes.");
                    }
                    mappedForgeFound = true;
                }
                var entries = jar.versionedStream()
                    .filter(file -> file.getName().endsWith(".class"))
                    .filter(file -> inScope(file.getName().replace('/', '.')))
                    .iterator();
                while (entries.hasNext()) {
                    try (var stream = jar.getInputStream(entries.next())) {
                        String binaryName = new ClassReader(stream).getClassName().replace('/', '.');
                        if (inScope(binaryName)) {
                            types.add(binaryName);
                            types.add(binaryName.replace('$', '.'));
                        }
                    }
                }
            }
        }
        if (!mappedForgeFound) {
            throw new IOException("Expected the mapped Forge 1.17.1-37.1.1 development archive on the classpath.");
        }
        checkCoverage(types);
        var lines = new ArrayList<>(types);
        lines.add(0, FORMAT);
        Files.write(output, lines);
    }

    static Set<String> read(Path file) throws IOException {
        List<String> lines = Files.readAllLines(file);
        if (lines.isEmpty() || !lines.get(0).equals(FORMAT)) {
            throw new IOException("Expected a Forge 1.17.1 type index with official mappings.");
        }
        Set<String> types = new TreeSet<>(lines.subList(1, lines.size()));
        checkCoverage(types);
        return types;
    }

    private static void checkCoverage(Set<String> types) throws IOException {
        if (!types.containsAll(REQUIRED_TYPES)) {
            throw new IOException("The target index is missing the expected Minecraft and Forge API classes.");
        }
    }

    private TargetIndex() {}
}
