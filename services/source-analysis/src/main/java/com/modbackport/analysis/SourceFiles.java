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
    static final long MAX_INPUT_BYTES = 32L * MAX_FILE_BYTES;
    private static final long MAX_EXPANSION_RATIO = 200;

    @FunctionalInterface
    private interface OpenStream {
        InputStream open() throws IOException;
    }

    record Entry(String path, long size, OpenStream content) {
        byte[] read(int limit) throws IOException {
            try (var stream = content.open()) {
                byte[] bytes = stream.readNBytes(limit + 1);
                if (bytes.length != size || bytes.length > limit) {
                    throw new IOException("A source file does not match its declared size.");
                }
                return bytes;
            }
        }
    }

    private final List<Entry> files;
    private final List<Entry> metadata;
    private final ZipFile archive;

    private SourceFiles(List<Entry> files, ZipFile archive) throws IOException {
        this.files = files.stream().filter(file -> file.path().endsWith(".java")).toList();
        this.metadata = files.stream().filter(file -> SourceMetadata.accepts(file.path())).toList();
        this.archive = archive;

        if (this.files.isEmpty() || this.files.size() > MAX_JAVA_FILES) {
            throw new IOException("Supply between 1 and " + MAX_JAVA_FILES + " Java source files.");
        }
        long total = 0;
        for (Entry file : this.files) {
            if (file.size() < 0 || file.size() > MAX_INPUT_BYTES - total) {
                throw new IOException("The Java source files exceed the total size limit.");
            }
            total += file.size();
        }
    }

    List<Entry> files() {
        return files;
    }

    List<Entry> metadata() {
        return metadata;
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

    private static List<Entry> directoryFiles(Path root) throws IOException {
        var files = new ArrayList<Entry>();
        int javaCount = 0;
        try (var walk = Files.walk(root)) {
            var paths = walk.filter(path -> Files.isRegularFile(path, NOFOLLOW_LINKS)).iterator();
            while (paths.hasNext()) {
                Path path = paths.next();
                String relative = root.relativize(path).toString().replace(path.getFileSystem().getSeparator(), "/");
                if (relative.endsWith(".java")) {
                    if (++javaCount > MAX_JAVA_FILES) {
                        throw new IOException("The source directory contains too many Java files.");
                    }
                } else if (!SourceMetadata.accepts(relative)) {
                    continue;
                }
                if (files.size() == MAX_ARCHIVE_ENTRIES) {
                    throw new IOException("The source directory contains too many files for analysis.");
                }
                files.add(new Entry(relative, Files.size(path), () -> Files.newInputStream(path, NOFOLLOW_LINKS)));
            }
        }
        files.sort(Comparator.comparing(Entry::path));
        return files;
    }

    private static List<Entry> archiveFiles(ZipFile archive) throws IOException {
        if (archive.size() > MAX_ARCHIVE_ENTRIES) {
            throw new IOException("The source ZIP contains too many entries.");
        }

        var files = new ArrayList<Entry>();
        var names = new HashSet<String>();
        var entries = archive.entries();
        while (entries.hasMoreElements()) {
            ZipEntry entry = entries.nextElement();
            String name = entry.getName();
            String path = entry.isDirectory() ? name.substring(0, name.length() - 1) : name;
            if (!isRelativePath(path) || !names.add(path.toLowerCase(Locale.ROOT))) {
                throw new IOException("The source ZIP contains an unsafe or duplicate path.");
            }
            if (entry.isDirectory() || !(path.endsWith(".java") || SourceMetadata.accepts(path))) {
                continue;
            }
            if (SourceMetadata.isLicence(path)) {
                files.add(new Entry(path, 0, InputStream::nullInputStream));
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
            files.add(new Entry(path, size, () -> archive.getInputStream(entry)));
        }
        files.sort(Comparator.comparing(Entry::path));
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
