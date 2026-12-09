package com.modbackport.analysis;

import com.google.gson.Gson;
import com.google.gson.JsonParseException;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.TreeMap;
import java.util.TreeSet;
import java.util.function.BiPredicate;
import java.util.jar.JarFile;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassVisitor;
import org.objectweb.asm.FieldVisitor;
import org.objectweb.asm.MethodVisitor;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.Type;

final class TargetIndex {
    static final String MAPPED_FORGE = "forge-1.17.1-37.1.1_mapped_official_1.17.1.jar";
    private static final String TARGET = "minecraft=1.17.1 forge=37.1.1 mappings=official";
    private static final String LEGACY_FORMAT = "modbackport-types-v1 " + TARGET;
    private static final Set<String> REQUIRED_TYPES = Set.of(
        "net.minecraft.world.level.Level",
        "net.minecraftforge.common.MinecraftForge",
        "net.minecraftforge.fml.common.Mod"
    );

    private record IndexedMethod(String name, int arity, boolean variadic) {
        boolean accepts(int arguments) {
            return variadic ? arguments >= arity - 1 : arguments == arity;
        }
    }

    private record TypeMembers(
        List<String> parents,
        Set<String> staticFields,
        List<IndexedMethod> staticMethods,
        Set<String> instanceFields,
        List<IndexedMethod> instanceMethods
    ) {}

    private record Catalog(int version, String target, Map<String, TypeMembers> types) {}

    private final Set<String> names = new HashSet<>();
    private final Map<String, TypeMembers> members = new HashMap<>();
    private final boolean instanceData;

    private TargetIndex(Set<String> names, boolean instanceData) throws IOException {
        this.instanceData = instanceData;
        if (!names.containsAll(REQUIRED_TYPES)) {
            throw new IOException("The target index is missing the expected Minecraft and Forge API classes.");
        }
        for (String name : names) {
            this.names.add(name);
            this.names.add(name.replace('$', '.'));
        }
    }

    static boolean inScope(String name) {
        return name.startsWith("net.minecraft.") || name.startsWith("net.minecraftforge.");
    }

    boolean hasType(String name) {
        return names.contains(name);
    }

    boolean hasMemberData() {
        return !members.isEmpty();
    }

    boolean hasInstanceData() {
        return instanceData;
    }

    boolean missingInstanceMethod(String owner, String name, int arity) {
        return hasInstanceData() && isMissing(owner, (typeName, type) ->
            methodExists(type.instanceMethods, name, arity) || methodExists(type.staticMethods, name, arity)
        );
    }

    boolean missingInstanceField(String owner, String name) {
        return hasInstanceData() && isMissing(owner, (typeName, type) ->
            type.instanceFields.contains(name) || type.staticFields.contains(name)
        );
    }

    private static boolean methodExists(List<IndexedMethod> methods, String name, int arity) {
        return methods.stream().anyMatch(method -> method.name.equals(name) && method.accepts(arity));
    }

    boolean missingStaticMethod(String owner, String name, int arity) {
        return isMissing(owner, (typeName, type) -> methodExists(type.staticMethods, name, arity));
    }

    boolean missingStaticFieldOrType(String owner, String name) {
        return isMissing(owner, (typeName, type) -> type.staticFields.contains(name) || hasType(typeName + "." + name));
    }

    boolean missingStaticImport(String owner, String name) {
        return isMissing(owner, (typeName, type) -> type.staticFields.contains(name) || hasType(typeName + "." + name)
            || type.staticMethods.stream().anyMatch(method -> method.name.equals(name)));
    }

    private boolean isMissing(String owner, BiPredicate<String, TypeMembers> contains) {
        var pending = new ArrayDeque<String>();
        var seen = new HashSet<String>();
        pending.add(owner);
        while (!pending.isEmpty()) {
            String name = pending.removeFirst();
            if (!seen.add(name) || (name.equals("java.lang.Object") && !hasInstanceData())) {
                continue;
            }
            var type = members.get(name);
            // Version-one indexes and ancestors outside the catalog cannot prove absence.
            if (type == null || contains.test(name, type)) {
                return false;
            }
            pending.addAll(type.parents);
        }
        return true;
    }

    static void build(Path classpathFile, Path output) throws IOException {
        var types = new TreeMap<String, TypeMembers>();
        var externalClasses = new HashMap<String, Path>();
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
                    .filter(file -> file.getName().endsWith(".class") && !file.getName().startsWith("META-INF/"))
                    .iterator();
                while (entries.hasNext()) {
                    var file = entries.next();
                    String entryName = qualified(file.getName().substring(0, file.getName().length() - ".class".length()));
                    if (!inScope(entryName)) {
                        externalClasses.putIfAbsent(entryName, path);
                        continue;
                    }
                    try (var stream = jar.getInputStream(file)) {
                        var reader = new ClassReader(stream);
                        String name = qualified(reader.getClassName());
                        if (inScope(name) && !types.containsKey(name)) {
                            types.put(name, readMembers(reader));
                        }
                    }
                }
            }
        }
        if (!mappedForgeFound) {
            throw new IOException("Expected the mapped Forge 1.17.1-37.1.1 development archive on the classpath.");
        }
        new TargetIndex(types.keySet(), true);
        try (var objectClass = Object.class.getResourceAsStream("Object.class")) {
            if (objectClass == null) {
                throw new IOException("Could not read the Java Object class from the toolchain.");
            }
            types.put("java.lang.Object", readMembers(new ClassReader(objectClass)));
        }
        addAncestorMembers(types, externalClasses);
        Files.writeString(output, new Gson().toJson(new Catalog(3, TARGET, types)) + "\n");
    }

    private static void addAncestorMembers(Map<String, TypeMembers> types, Map<String, Path> externalClasses) throws IOException {
        var pending = new ArrayDeque<String>();
        var attempted = new HashSet<String>();
        types.values().forEach(type -> pending.addAll(type.parents));
        while (!pending.isEmpty()) {
            String name = pending.removeFirst();
            if (types.containsKey(name) || !attempted.add(name)) {
                continue;
            }
            TypeMembers type = externalMembers(name, externalClasses.get(name));
            if (type != null) {
                types.put(name, type);
                pending.addAll(type.parents);
            }
        }
    }

    private static TypeMembers externalMembers(String name, Path library) throws IOException {
        String entry = name.replace('.', '/') + ".class";
        try (var stream = ClassLoader.getPlatformClassLoader().getResourceAsStream(entry)) {
            if (stream != null) {
                return readMembers(new ClassReader(stream));
            }
        }
        if (library == null) {
            return null;
        }
        try (var jar = new JarFile(library.toFile(), false, JarFile.OPEN_READ, Runtime.Version.parse("16"))) {
            var file = jar.getJarEntry(entry);
            if (file == null) {
                return null;
            }
            try (var stream = jar.getInputStream(file)) {
                var reader = new ClassReader(stream);
                return name.equals(qualified(reader.getClassName())) ? readMembers(reader) : null;
            }
        }
    }

    static TargetIndex read(Path file) throws IOException {
        String contents = Files.readString(file);
        if (contents.lines().findFirst().orElse("").equals(LEGACY_FORMAT)) {
            return new TargetIndex(new HashSet<>(contents.lines().skip(1).toList()), false);
        }
        try {
            var catalog = new Gson().fromJson(contents, Catalog.class);
            if (catalog != null && (catalog.version == 2 || catalog.version == 3)
                    && TARGET.equals(catalog.target) && catalog.types != null) {
                if (catalog.version == 3 && !catalog.types.containsKey("java.lang.Object")) {
                    throw new IOException("The target API index is missing the Java Object class.");
                }
                var index = new TargetIndex(catalog.types.keySet(), catalog.version == 3);
                for (var entry : catalog.types.entrySet()) {
                    var type = entry.getValue();
                    if (type == null || type.parents == null || type.staticFields == null || type.staticMethods == null
                            || (catalog.version == 3 && (type.instanceFields == null || type.instanceMethods == null))) {
                        throw new IOException("The target API index has an incomplete class entry.");
                    }
                    index.members.put(entry.getKey(), type);
                    index.members.putIfAbsent(entry.getKey().replace('$', '.'), type);
                }
                return index;
            }
        } catch (JsonParseException exception) {
            throw new IOException("The target API index is invalid.", exception);
        }
        throw new IOException("Expected a Forge 1.17.1 API index with official mappings.");
    }

    private static TypeMembers readMembers(ClassReader reader) {
        var parents = new ArrayList<String>();
        if (reader.getSuperName() != null) {
            parents.add(qualified(reader.getSuperName()));
        }
        Arrays.stream(reader.getInterfaces()).map(TargetIndex::qualified).forEach(parents::add);
        var staticFields = new TreeSet<String>();
        var instanceFields = new TreeSet<String>();
        var staticMethods = new ArrayList<IndexedMethod>();
        var instanceMethods = new ArrayList<IndexedMethod>();
        reader.accept(new ClassVisitor(Opcodes.ASM9) {
            @Override
            public FieldVisitor visitField(int access, String name, String descriptor, String signature, Object value) {
                var fields = (access & Opcodes.ACC_STATIC) != 0 ? staticFields : instanceFields;
                fields.add(name);
                return null;
            }

            @Override
            public MethodVisitor visitMethod(int access, String name, String descriptor, String signature, String[] exceptions) {
                if (!name.startsWith("<")) {
                    var methods = (access & Opcodes.ACC_STATIC) != 0 ? staticMethods : instanceMethods;
                    methods.add(new IndexedMethod(name, Type.getArgumentCount(descriptor), (access & Opcodes.ACC_VARARGS) != 0));
                }
                return null;
            }
        }, ClassReader.SKIP_CODE | ClassReader.SKIP_DEBUG | ClassReader.SKIP_FRAMES);
        return new TypeMembers(parents, staticFields, staticMethods, instanceFields, instanceMethods);
    }

    private static String qualified(String name) {
        return name.replace('/', '.');
    }
}
