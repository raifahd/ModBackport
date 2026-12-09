package com.modbackport.analysis;

import static java.nio.file.LinkOption.NOFOLLOW_LINKS;

import java.io.IOException;
import java.io.InputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;

final class SourceFiles implements AutoCloseable {
    static final int MAX_FILE_BYTES = 1024 * 1024;
    private static final int MAX_JAVA_FILES = 3000;
    private static final int MAX_ARCHIVE_ENTRIES = 12000;
    private static final long MAX_INPUT_BYTES = 32L * MAX_FILE_BYTES;
    private static final long MAX_EXPANSION_RATIO = 200;

    @FunctionalInterface
    private interface OpenStream {
        InputStream open() throws IOException;
    }

    record JavaFile(String path, long size, OpenStream content) {
        byte[] read() throws IOException {
            try (var stream = content.open()) {
                byte[] bytes = stream.readNBytes(MAX_FILE_BYTES + 1);
                if (bytes.length != size || bytes.length > MAX_FILE_BYTES) {
                    throw new IOException("A Java file does not match its declared size.");
                }
                return bytes;
            }
        }
    }

    private final List<JavaFile> files;
    private final ZipFile archive;

    private SourceFiles(List<JavaFile> files, ZipFile archive) throws IOException {
        this.files = files;
        this.archive = archive;

        if (files.isEmpty() || files.size() > MAX_JAVA_FILES) {
            throw new IOException("Supply between 1 and " + MAX_JAVA_FILES + " Java source files.");
        }
        long total = 0;
        for (JavaFile file : files) {
            if (file.size() < 0 || file.size() > MAX_INPUT_BYTES - total) {
                throw new IOException("The Java source files exceed the total size limit.");
            }
            total += file.size();
        }
    }

    List<JavaFile> files() {
        return files;
    }

    static SourceFiles open(Path input) throws IOException {
        if (Files.isDirectory(input, NOFOLLOW_LINKS)) {
            return new SourceFiles(directoryFiles(input), null);
        }
        if (!Files.isRegularFile(input, NOFOLLOW_LINKS)
                || !input.getFileName().toString().toLowerCase(Locale.ROOT).endsWith(".zip")) {
            throw new IOException("Expected a Java source directory or ZIP file.");
        }
        if (Files.size(input) > MAX_INPUT_BYTES) {
            throw new IOException("The source ZIP exceeds 32 MiB.");
        }
        var archive = new ZipFile(input.toFile());
        boolean opened = false;
        try {
            var source = new SourceFiles(archiveFiles(archive), archive);
            opened = true;
            return source;
        } finally {
            if (!opened) {
                archive.close();
            }
        }
    }

    private static List<JavaFile> directoryFiles(Path root) throws IOException {
        List<Path> paths;
        try (var walk = Files.walk(root)) {
            paths = walk.filter(path -> Files.isRegularFile(path, NOFOLLOW_LINKS))
                .filter(path -> path.toString().endsWith(".java"))
                .limit(MAX_JAVA_FILES + 1L)
                .sorted()
                .toList();
        }
        var files = new ArrayList<JavaFile>(paths.size());
        for (Path path : paths) {
            String relative = root.relativize(path).toString().replace(path.getFileSystem().getSeparator(), "/");
            files.add(new JavaFile(relative, Files.size(path), () -> Files.newInputStream(path, NOFOLLOW_LINKS)));
        }
        return files;
    }

    private static List<JavaFile> archiveFiles(ZipFile archive) throws IOException {
        if (archive.size() > MAX_ARCHIVE_ENTRIES) {
            throw new IOException("The source ZIP contains too many entries.");
        }

        var files = new ArrayList<JavaFile>();
        var names = new HashSet<String>();
        var entries = archive.entries();
        while (entries.hasMoreElements()) {
            ZipEntry entry = entries.nextElement();
            String name = entry.getName();
            String path = entry.isDirectory() ? name.substring(0, name.length() - 1) : name;
            if (!isRelativePath(path) || !names.add(path.toLowerCase(Locale.ROOT))) {
                throw new IOException("The source ZIP contains an unsafe or duplicate path.");
            }
            if (entry.isDirectory() || !path.endsWith(".java")) {
                continue;
            }
            long size = entry.getSize();
            long compressed = entry.getCompressedSize();
            if (size < 0 || compressed < 0 || compressed > MAX_INPUT_BYTES
                    || size > Math.max(MAX_FILE_BYTES, compressed * MAX_EXPANSION_RATIO)) {
                throw new IOException("A Java file in the source ZIP exceeds its expansion limit.");
            }
            if (entry.getMethod() != ZipEntry.STORED && entry.getMethod() != ZipEntry.DEFLATED) {
                throw new IOException("The source ZIP uses an unsupported compression method.");
            }
            if (files.size() == MAX_JAVA_FILES) {
                throw new IOException("The source ZIP contains too many Java files.");
            }
            files.add(new JavaFile(path, size, () -> archive.getInputStream(entry)));
        }
        files.sort(Comparator.comparing(JavaFile::path));
        return files;
    }

    private static boolean isRelativePath(String path) {
        if (path.length() > 1024 || path.indexOf('\\') >= 0 || path.indexOf(':') >= 0
                || path.codePoints().anyMatch(Character::isISOControl)) {
            return false;
        }
        for (String part : path.split("/", -1)) {
            if (part.isEmpty() || part.equals(".") || part.equals("..")) {
                return false;
            }
        }
        return true;
    }

    @Override
    public void close() throws IOException {
        if (archive != null) {
            archive.close();
        }
    }
}
