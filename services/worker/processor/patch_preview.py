"""Produce a reviewable text patch from two authorized local source ZIPs."""
import argparse
from difflib import diff_bytes, unified_diff
from io import BytesIO
from pathlib import Path
from sys import stderr, stdout
from zipfile import BadZipFile, ZipFile
from zlib import error as CompressionError

from .archive import INPUT_CAP, InvalidArchive, check_central_directory, checked_entries

SOURCE_SUFFIXES = (".java", ".kt", ".scala")
MANIFESTS = ("meta-inf/mods.toml", "meta-inf/neoforge.mods.toml", "fabric.mod.json", "quilt.mod.json")
MAX_FILE_BYTES = 256 * 1024
MAX_TOTAL_BYTES = 16 * 1024 * 1024
MAX_PATCH_BYTES = 1024 * 1024
MAX_LINES = 4000


def selected(path: str) -> bool:
    if path.endswith(SOURCE_SUFFIXES):
        return True
    lower = path.casefold()
    return any(lower == name or lower.endswith("/" + name) for name in MANIFESTS)


def read_sources(data: bytes) -> dict[str, bytes]:
    if len(data) > INPUT_CAP:
        raise InvalidArchive("The source ZIP exceeds 32 MiB.")
    check_central_directory(data)
    files = {}
    total = 0
    with ZipFile(BytesIO(data)) as archive:
        entries = list(checked_entries(archive))
        paths = [entry.filename.split("/") for entry in entries if not entry.is_dir()]
        wrappers = {path[0] for path in paths}
        # Normalize the single wrapper commonly added by source-release ZIPs.
        wrap = (
            len(wrappers) == 1
            and all(len(path) > 1 for path in paths)
            and any(path[1:3] == ["src", "main"] for path in paths)
            and next(iter(wrappers)) != "src"
        )
        for entry in entries:
            if entry.is_dir() or not selected(entry.filename):
                continue
            path = entry.filename.partition("/")[2] if wrap else entry.filename
            total += entry.file_size
            if entry.file_size > MAX_FILE_BYTES or total > MAX_TOTAL_BYTES:
                raise InvalidArchive("Selected source files exceed the patch review limits.")
            with archive.open(entry) as source:
                body = source.read(MAX_FILE_BYTES + 1)
            if len(body) != entry.file_size or b"\0" in body:
                raise InvalidArchive("A selected source file is malformed or binary.")
            body.decode("utf-8")
            # Do not let Python interpret lone carriage returns as independent Git lines.
            if b"\r" in body.replace(b"\r\n", b""):
                raise InvalidArchive("A selected source file uses unsupported line endings.")
            files[path] = body
    if not files:
        raise InvalidArchive("The ZIP contains no supported source files or loader manifests.")
    return files


def git_path(path: str, prefix: str) -> bytes:
    raw = (prefix + "/" + path).encode("utf-8")
    if all(33 <= value < 127 and value not in (34, 92) for value in raw):
        return raw
    escaped = b"".join(
        bytes([value]) if 33 <= value < 127 and value not in (34, 92) else f"\\{value:03o}".encode()
        for value in raw
    )
    return b'"' + escaped + b'"'


def patch_lines(data: bytes | None) -> list[bytes]:
    lines = data.splitlines(keepends=True) if data else []
    if len(lines) > MAX_LINES:
        raise InvalidArchive("A changed file contains too many lines for patch review.")
    return lines


def make_patch(before: dict[str, bytes], after: dict[str, bytes]) -> bytes:
    patch = bytearray()
    for name in sorted(before.keys() | after.keys()):
        old, new = before.get(name), after.get(name)
        if old == new:
            continue
        if (old is None and new == b"") or (new is None and old == b""):
            raise InvalidArchive("An empty file was added or deleted. Review that change separately.")
        old_label = git_path(name, "a") if old is not None else b"/dev/null"
        new_label = git_path(name, "b") if new is not None else b"/dev/null"
        diff = diff_bytes(unified_diff, patch_lines(old), patch_lines(new), fromfile=old_label, tofile=new_label)
        for line in diff:
            patch.extend(line)
            if not line.endswith(b"\n"):
                patch.extend(b"\n\\ No newline at end of file\n")
            if len(patch) > MAX_PATCH_BYTES:
                raise InvalidArchive("The patch exceeds the review size limit.")
    return bytes(patch)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original", type=Path)
    parser.add_argument("revised", type=Path)
    args = parser.parse_args()
    try:
        with args.original.open("rb") as original, args.revised.open("rb") as revised:
            before = read_sources(original.read(INPUT_CAP + 1))
            after = read_sources(revised.read(INPUT_CAP + 1))
        stdout.buffer.write(make_patch(before, after))
    except (OSError, BadZipFile, InvalidArchive, UnicodeError, EOFError, CompressionError) as error:
        print(f"Patch preview: {error}", file=stderr)
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
