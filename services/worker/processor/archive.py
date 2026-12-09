"""Read bounded archive evidence without extracting or interpreting executable entries."""
from collections import Counter, defaultdict
from io import BytesIO
import json
import re
import stat
import struct
import tomllib
from zipfile import BadZipFile, ZIP_DEFLATED, ZIP_STORED, ZipFile
from zlib import error as zlib_error

INPUT_CAP = 32 * 1024 * 1024
OUTPUT_CAP = 1024 * 1024
MAX_ENTRIES = 12000
MAX_EXPANDED = 256 * 1024 * 1024
MAX_METADATA = 128 * 1024
TARGET_JAVA = 16
TARGET_CLASS_MAJOR = 60
MAX_BLOCKER_SAMPLES = 20
FILES = {
    "meta-inf/manifest.mf": "manifest",
    "meta-inf/mods.toml": "forge",
    "meta-inf/neoforge.mods.toml": "neoforge",
    "neoforge.mods.toml": "neoforge",
    "fabric.mod.json": "fabric",
    "mcmod.info": "legacy",
}
VERSIONED = re.compile(r"META-INF/versions/([1-9][0-9]{0,3})/(.+)")


class InvalidArchive(ValueError):
    pass


def clean(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    value = "".join(ch for ch in value if ch.isprintable())[:512].strip()
    return value or None


def strings(value: object) -> list[str]:
    return [part for v in (value[:50] if isinstance(value, list) else [value]) if (part := clean(v))]


def manifest(raw: bytes) -> dict[str, str]:
    unfolded = raw.decode("utf-8", errors="replace").replace("\r\n", "\n").replace("\n ", "").split("\n\n", 1)[0]
    result = {}
    for line in unfolded.splitlines()[:80]:
        key, sep, value = line.partition(":")
        if sep and (key := clean(key)) and (value := clean(value)):
            result[key.lower()] = value
    return result


def is_mixin_metadata(path: str) -> bool:
    name = path.rsplit("/", 1)[-1].lower()
    return name.endswith(".json") and any(part in {"mixin", "mixins", "refmap"} for part in name.split("."))


def check_central_directory(data: bytes) -> None:
    # Check the directory before ZipFile allocates a ZipInfo object per entry.
    mark = data.rfind(b"PK\x05\x06", max(0, len(data) - 65557))
    if mark < 0 or mark + 22 > len(data):
        raise InvalidArchive("invalid_archive")
    disk, directory_disk, disk_entries, total, length, offset, comment = struct.unpack_from("<4H2IH", data, mark + 4)
    if disk or directory_disk or disk_entries != total or mark + 22 + comment != len(data):
        raise InvalidArchive("invalid_archive")
    if total > MAX_ENTRIES:
        raise InvalidArchive("archive_entry_limit")
    if total == 0 or offset + length != mark:
        raise InvalidArchive("invalid_archive")
    position = offset
    count = 0
    while position < mark:
        if position + 46 > mark or data[position:position + 4] != b"PK\x01\x02":
            raise InvalidArchive("invalid_archive")
        name, extra, entry_comment = struct.unpack_from("<3H", data, position + 28)
        position += 46 + name + extra + entry_comment
        count += 1
        if count > MAX_ENTRIES:
            raise InvalidArchive("archive_entry_limit")
    if position != mark or count != total:
        raise InvalidArchive("invalid_archive")


def checked_entries(archive: ZipFile):
    entries = archive.infolist()
    if not entries or len(entries) > MAX_ENTRIES:
        raise InvalidArchive("archive_entry_limit")
    seen: set[str] = set()
    expanded = 0
    for entry in entries:
        path = entry.orig_filename
        canonical = path.rstrip("/").casefold()
        if (
            not canonical or "\\" in path or ":" in path
            or len(path) > 1024 or any(not ch.isprintable() for ch in path)
            or path.startswith("/") or any(part in ("", ".", "..") for part in path.rstrip("/").split("/"))
            or canonical in seen or stat.S_ISLNK(entry.external_attr >> 16)
        ):
            raise InvalidArchive("unsafe_archive_entry")
        seen.add(canonical)
        if entry.flag_bits & 1 or entry.compress_type not in (ZIP_STORED, ZIP_DEFLATED):
            raise InvalidArchive("unsupported_archive_entry")
        expanded += entry.file_size
        if expanded > MAX_EXPANDED or entry.file_size > max(1024 * 1024, 200 * entry.compress_size):
            raise InvalidArchive("archive_expansion_limit")
        yield entry


def metadata_file(archive, entry, kind):
    if entry.file_size > MAX_METADATA:
        raise InvalidArchive("metadata_size_limit")
    text = archive.read(entry)
    if kind == "manifest":
        return manifest(text)
    return tomllib.loads(text.decode()) if kind in ("forge", "neoforge") else json.loads(text)


class Evidence:
    def __init__(self):
        self.mods: list[dict] = []
        self.dependencies: list[dict] = []
        self.licences: set[str] = set()
        self.minecraft: set[str] = set()
        self.loaders: set[str] = set()
        self.markers: set[str] = set()
        self.sources: list[str] = []
        self.skipped: Counter[str] = Counter()

    def mod(self, data: dict, key: str) -> str | None:
        identifier = clean(data.get(key))
        if identifier and len(self.mods) < 50:
            self.mods.append({"id": identifier, "version": clean(data.get("version")), "name": clean(data.get("displayName", data.get("name")))})
        return identifier

    def dependency(self, owner, identifier, constraint, required=None, side=None):
        owner, identifier = clean(owner), clean(identifier)
        if not owner or not identifier:
            return
        if len(self.dependencies) >= 100:
            self.skipped["dependency_limit"] += 1
            return
        constraints = strings(constraint)
        value = " || ".join(constraints)[:512] or None
        self.dependencies.append({"owner": owner, "id": identifier, "constraint": value, "required": required if isinstance(required, bool) else None, "side": clean(side)})
        if value and identifier in ("minecraft", "forge", "neoforge", "fabricloader"):
            (self.minecraft if identifier == "minecraft" else self.loaders).add(value)

    def read(self, kind: str, data) -> None:
        if kind == "legacy":
            mods = data.get("modList", []) if isinstance(data, dict) else data
            if not isinstance(mods, list):
                raise ValueError()
            self.markers.add("legacy_forge")
            for item in mods[:50]:
                if isinstance(item, dict):
                    owner = self.mod(item, "modid")
                    self.licences.update(strings(item.get("license")))
                    self.minecraft.update(strings(item.get("mcversion")))
                    for dependency in strings(item.get("dependencies")):
                        identifier, _, constraint = dependency.partition("@")
                        self.dependency(owner, identifier, constraint)
            return
        if not isinstance(data, dict):
            raise ValueError()
        self.licences.update(strings(data.get("license")))
        if kind == "fabric":
            self.markers.add("fabric")
            owner = self.mod(data, "id")
            for group in ("depends", "recommends", "suggests", "breaks", "conflicts"):
                deps = data.get(group)
                if isinstance(deps, dict):
                    for identifier, constraint in deps.items():
                        if group in ("breaks", "conflicts"):
                            self.skipped["incompatible_fabric_dependency_declarations"] += 1
                        else:
                            self.dependency(owner, identifier, constraint, group == "depends", data.get("environment"))
            return
        dependencies = data.get("dependencies")
        inferred_neoforge = isinstance(dependencies, dict) and any(
            isinstance(dep, dict) and dep.get("modId") == "neoforge"
            for items in dependencies.values() if isinstance(items, list) for dep in items
        )
        self.markers.add("neoforge" if inferred_neoforge else kind)
        self.loaders.update(strings(data.get("loaderVersion")))
        mods = data.get("mods")
        if isinstance(mods, list):
            for item in mods[:50]:
                if isinstance(item, dict):
                    self.mod(item, "modId")
        if isinstance(dependencies, dict):
            for owner, items in dependencies.items():
                if isinstance(items, list):
                    for dep in items:
                        if isinstance(dep, dict):
                            mandatory = dep.get("mandatory", dep.get("type") == "required" if "type" in dep else None)
                            self.dependency(owner, dep.get("modId"), dep.get("versionRange"), mandatory, dep.get("side"))


def inspect(data: bytes) -> dict:
    check_central_directory(data)
    evidence = Evidence()
    headers: dict[str, Counter] = defaultdict(Counter)
    attributes = {}
    target_headers: dict[str, dict[int, tuple[str, int | None]]] = defaultdict(dict)
    malformed = 0
    try:
        with ZipFile(BytesIO(data)) as archive:
            for entry in checked_entries(archive):
                path = entry.filename
                kind = FILES.get(path.casefold())
                if kind:
                    evidence.sources.append(path)
                    try:
                        decoded = metadata_file(archive, entry, kind)
                        if kind == "manifest":
                            attributes = decoded
                        else:
                            evidence.read(kind, decoded)
                    except InvalidArchive:
                        raise
                    except (UnicodeError, ValueError, RecursionError):
                        if kind != "manifest":
                            evidence.markers.add({"legacy": "legacy_forge"}.get(kind, kind))
                        evidence.skipped["invalid_metadata"] += 1
                elif path.lower().endswith(".jar"):
                    evidence.skipped["nested_jar"] += 1
                elif path.endswith(".class"):
                    versioned = VERSIONED.fullmatch(path)
                    release = int(versioned[1]) if versioned else 0
                    if path.startswith("META-INF/versions/") and (not versioned or release < 9 or versioned[2].startswith("META-INF/")):
                        evidence.skipped["invalid_multi_release_path"] += 1
                        continue
                    location = f"multi_release/{versioned[1]}" if versioned else "base"
                    if release > TARGET_JAVA and location not in headers and len(headers) >= 42:
                        evidence.skipped["class_location_limit"] += 1
                        continue
                    with archive.open(entry) as stream:
                        header = stream.read(8)
                    major = int.from_bytes(header[6:], "big") if len(header) == 8 and header[:4] == b"\xca\xfe\xba\xbe" else 0
                    if major < 45:
                        malformed += 1
                    else:
                        headers[location][major] += 1
                    if release <= TARGET_JAVA:
                        logical_path = versioned[2] if versioned else path
                        target_headers[logical_path][release] = (path, major if major >= 45 else None)
                elif not entry.is_dir():
                    evidence.skipped["other_entries"] += 1
    except (BadZipFile, OSError, EOFError, struct.error, zlib_error) as error:
        raise InvalidArchive("invalid_archive") from error

    loaders = {"forge" if marker == "legacy_forge" else marker for marker in evidence.markers}
    loader = next(iter(loaders)) if len(loaders) == 1 else "ambiguous" if loaders else "unknown"
    multi_release = attributes.get("multi-release", "").lower() == "true"
    selected = [
        versions[max(versions)] if multi_release else versions[0]
        for versions in target_headers.values()
        if multi_release or 0 in versions
    ]
    above_target = sorted(
        (path, major) for path, major in selected if major is not None and major > TARGET_CLASS_MAJOR
    )
    for field in ("license", "licence", "bundle-license"):
        evidence.licences.update(strings(attributes.get(field)))
    return {
        "loader": loader,
        "loader_markers": sorted(evidence.markers),
        "sources": evidence.sources,
        "mods": evidence.mods,
        "manifest": attributes,
        "minecraft_constraints": sorted(evidence.minecraft),
        "loader_constraints": sorted(evidence.loaders),
        "dependencies": evidence.dependencies,
        "licences": sorted(evidence.licences)[:50],
        "class_major_by_location": dict(headers),
        "highest_class_major": max((major for group in headers.values() for major in group), default=None),
        "malformed_class_headers": malformed,
        "java_evidence": "above_java_16" if above_target else "headers_within_java_16" if selected and all(major is not None for _, major in selected) else "unknown",
        "java_target_headers": {
            "above_target_count": len(above_target),
            "examples": [{"path": path, "major": major} for path, major in above_target[:MAX_BLOCKER_SAMPLES]],
        },
        "skipped": dict(evidence.skipped),
    }
