"""Compile and remap reviewed Forge source using only the baked-in toolchain."""
from errno import ENAMETOOLONG, ENOSPC
from io import BytesIO
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import NamedTemporaryFile, TemporaryDirectory
import tomllib
from typing import Literal
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile
from zlib import error as ZlibError

if __package__:
    from .archive import INPUT_CAP, MAX_METADATA, InvalidArchive, check_central_directory, checked_entries, is_mixin_metadata
    from .archive import manifest as parse_manifest
    from .version_ranges import includes_version
else:
    # Python's isolated mode omits the script directory from the import path.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from archive import INPUT_CAP, MAX_METADATA, InvalidArchive, check_central_directory, checked_entries, is_mixin_metadata
    from archive import manifest as parse_manifest
    from version_ranges import includes_version

CANDIDATE_CAP = 16 * 1024 * 1024
STAGING_CAP = 96 * 1024 * 1024
MOD_ID = re.compile(r"[a-z][a-z0-9_]{1,63}")
LICENCE = re.compile(r"(licen[cs]e|copying|copyright|notice)([._-].*)?", re.IGNORECASE)
LOADER_FILES = {"fabric.mod.json", "quilt.mod.json", "neoforge.mods.toml", "meta-inf/neoforge.mods.toml", "mcmod.info"}


class BuildProblem(ValueError):
    def __init__(self, detail: str, *, failed: bool = False):
        super().__init__(detail)
        self.failed = failed


def require_target(label: str, constraint: object, target: str) -> None:
    match = includes_version(constraint, target) if isinstance(constraint, str) else None
    if match is not True:
        detail = "excludes" if match is False else "does not clearly include"
        raise BuildProblem(f"The {label} version range {detail} {target}. Review META-INF/mods.toml.")


def validate_manifest(raw: bytes) -> None:
    try:
        manifest = tomllib.loads(raw.decode("utf-8"))
    except (UnicodeError, ValueError, RecursionError):
        raise BuildProblem("META-INF/mods.toml is not valid UTF-8 TOML.") from None
    if manifest.get("modLoader") != "javafml":
        raise BuildProblem("The Forge manifest must use the javafml loader.")
    if b"${" in raw:
        raise BuildProblem("Replace Gradle placeholders in META-INF/mods.toml with reviewed literal values.")
    licence = manifest.get("license")
    if not isinstance(licence, str) or not licence.strip():
        raise BuildProblem("Declare the licence in META-INF/mods.toml and include any required notices.")
    require_target("JavaFML", manifest.get("loaderVersion"), "37")
    mods = manifest.get("mods")
    owners = set()
    if not isinstance(mods, list) or not mods:
        raise BuildProblem("META-INF/mods.toml must declare at least one mod.")
    for mod in mods:
        identifier = mod.get("modId") if isinstance(mod, dict) else None
        if (
            not isinstance(identifier, str) or not MOD_ID.fullmatch(identifier)
            or identifier in owners or identifier in ("minecraft", "forge")
        ):
            raise BuildProblem("META-INF/mods.toml must declare distinct, valid Forge mod IDs.")
        for field in ("version", "displayName"):
            value = mod.get(field)
            if not isinstance(value, str) or not value.strip():
                raise BuildProblem(f"Each mod in META-INF/mods.toml needs a literal {field}.")
        owners.add(identifier)
    dependencies = manifest.get("dependencies", {})
    if not isinstance(dependencies, dict) or dependencies.keys() - owners:
        raise BuildProblem("Check the mod IDs in the dependency tables in META-INF/mods.toml.")
    external_dependencies = set()
    for entries in dependencies.values():
        if not isinstance(entries, list):
            raise BuildProblem("Use Forge 37 dependency tables in META-INF/mods.toml.")
        for dep in entries:
            identifier = dep.get("modId") if isinstance(dep, dict) else None
            if not isinstance(identifier, str) or not MOD_ID.fullmatch(identifier) or type(dep.get("mandatory")) is not bool:
                raise BuildProblem("Each Forge 37 dependency needs a modId and a boolean mandatory field.")
            if identifier in ("minecraft", "forge"):
                require_target(identifier, dep.get("versionRange"), {"minecraft": "1.17.1", "forge": "37.1.1"}[identifier])
            elif identifier not in owners and dep["mandatory"]:
                external_dependencies.add(identifier)
    if external_dependencies:
        shown = ", ".join(sorted(external_dependencies)[:8])
        remaining = len(external_dependencies) - 8
        if remaining > 0:
            shown += f" and {remaining} more"
        raise BuildProblem(
            f"This project needs external Forge mods ({shown}). Find Forge 1.17.1 releases for them. "
            "The isolated builder currently supports projects whose required mods are in the source ZIP or the trusted toolchain."
        )


def stage(data: bytes, work: Path) -> tuple[list[Path], Path]:
    """Find one conventional main source set and stage Java, resources and licence notices."""
    check_central_directory(data)
    with ZipFile(BytesIO(data)) as archive:
        entries = list(checked_entries(archive))
        layouts = {}
        for entry in entries:
            parts = entry.filename.rstrip("/").split("/")
            for offset in range(len(parts) - 2):
                if parts[offset:offset + 2] == ["src", "main"] and parts[offset + 2] in (
                    "java", "resources", "kotlin", "scala", "groovy",
                ):
                    layouts.setdefault(tuple(parts[:offset]), []).append((entry, parts[offset + 2], parts[offset + 3:]))
                    break
        if len(layouts) != 1:
            raise BuildProblem("Use one Forge module with src/main/java and src/main/resources in the ZIP.")
        (root, contents), = layouts.items()
        resource_entries = {
            "/".join(parts).casefold(): entry for entry, kind, parts in contents
            if kind == "resources" and not entry.is_dir()
        }
        jar_manifest = resource_entries.get("meta-inf/manifest.mf")
        uses_mixins = any(is_mixin_metadata(name) for name in resource_entries)
        if jar_manifest is not None and jar_manifest.file_size <= MAX_METADATA:
            uses_mixins |= "mixinconfigs" in parse_manifest(archive.read(jar_manifest))
        uses_jarjar = "meta-inf/jarjar/metadata.json" in resource_entries
        if uses_mixins or uses_jarjar:
            features = [label for present, label in (
                (uses_mixins, "Mixin configuration or refmaps"), (uses_jarjar, "Forge Jar-in-Jar dependencies"),
            ) if present]
            raise BuildProblem(f"This mod needs custom build support for {' and '.join(features)}.")
        resources = work / "resources"
        resources.mkdir()
        paths = []
        total = 0
        for entry, kind, parts in contents:
            if entry.is_dir():
                continue
            if kind not in ("java", "resources"):
                raise BuildProblem("This build supports Java source only.")
            relative = "/".join(parts)
            if kind == "java" and not relative.endswith(".java"):
                continue
            if kind == "java" and relative == "module-info.java":
                raise BuildProblem("JPMS module descriptors require a custom build.")
            if kind == "resources":
                name = relative.lower()
                if name in LOADER_FILES:
                    raise BuildProblem("Select only the Forge module and its Forge resources.")
                if name in {"meta-inf/manifest.mf", "meta-inf/accesstransformer.cfg", "meta-inf/coremods.json"}:
                    raise BuildProblem("Custom manifests, access transformers and coremods require a custom build.")
                if name.endswith((".class", ".jar")) or (name.startswith("meta-inf/") and name.endswith((".sf", ".rsa", ".dsa", ".ec"))):
                    raise BuildProblem("Remove bundled classes, JARs and signatures from the resources.")
            total += entry.file_size
            if total > STAGING_CAP:
                raise BuildProblem("The Java source and resources exceed the build size limit.")
            destination = (work / "java" if kind == "java" else resources).joinpath(*parts)
            write_entry(archive, entry, destination)
            if kind == "java":
                paths.append(destination)
        if not paths:
            raise BuildProblem("No Java source files were found in src/main/java.")
        manifest = resources / "META-INF" / "mods.toml"
        if not manifest.is_file() or manifest.stat().st_size > MAX_METADATA:
            raise BuildProblem("Include a readable src/main/resources/META-INF/mods.toml within the metadata size limit.")
        validate_manifest(manifest.read_bytes())
        included_names = {path.name.casefold() for path in resources.iterdir()}
        for entry in entries:
            parts = tuple(entry.filename.split("/"))
            if not entry.is_dir() and parts[:-1] in (root, ()) and LICENCE.fullmatch(parts[-1]):
                if Path(parts[-1]).suffix.casefold() in (".class", ".jar"):
                    raise BuildProblem("Licence and notice files must be packaged as resources without bundled code.")
                if parts[-1].casefold() in included_names:
                    raise BuildProblem("A licence or notice filename is duplicated. Keep all required notices under distinct names.")
                total += entry.file_size
                if total > STAGING_CAP:
                    raise BuildProblem("The source, resources and licence notices exceed the build size limit.")
                write_entry(archive, entry, resources / parts[-1])
                included_names.add(parts[-1].casefold())
    return paths, resources


def write_entry(archive, entry, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    with archive.open(entry) as source, destination.open("xb") as output:
        shutil.copyfileobj(source, output, length=65536)


def build(data: bytes, work: Path, *, toolchain: Path = Path("/forge"), jdk: Path = Path("/opt/jdk")) -> bytes:
    paths, resources = stage(data, work)
    classpath = ":".join((toolchain / "classpath.txt").read_text().splitlines())
    classes = work / "classes"
    classes.mkdir()
    empty = work / "empty"
    empty.mkdir()
    sources = work / "sources.txt"
    sources.write_text("".join('"' + str(path).replace('"', '\\"') + '"\n' for path in paths), encoding="utf-8")
    diagnostics = work / "javac.log"
    with diagnostics.open("wb") as log:
        compiled = subprocess.run([
            str(jdk / "bin/javac"), "-J-Xmx384m", "-J-XX:ActiveProcessorCount=2",
            "--release", "16", "-encoding", "UTF-8", "-proc:none", "-implicit:none",
            "-sourcepath", str(empty), "-classpath", classpath, "-d", str(classes),
            "-Xmaxerrs", "10", f"@{sources}",
        ], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=log)
    if compiled.returncode:
        with diagnostics.open("rb") as log:
            first_line = log.readline(300).decode("utf-8", errors="replace").strip()
        message = "".join(ch for ch in first_line if ch.isprintable()).replace(str(work) + "/", "")
        raise BuildProblem("Java compilation failed. " + message, failed=True)
    if not any(classes.rglob("*.class")):
        raise BuildProblem("Java compilation produced no classes.", failed=True)
    development = work / "development.jar"
    with ZipFile(development, "w", ZIP_DEFLATED) as jar:
        jar.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\r\n\r\n")
        if not (resources / "pack.mcmeta").is_file():
            jar.writestr("pack.mcmeta", json.dumps({"pack": {"description": "Mod resources", "pack_format": 7}}) + "\n")
        for directory in (classes, resources):
            for file in sorted(directory.rglob("*")):
                if file.is_file():
                    jar.write(file, file.relative_to(directory).as_posix())
    candidate = work / "candidate.jar"
    remapped = subprocess.run([
        str(jdk / "bin/java"), "-Xmx512m", "-XX:ActiveProcessorCount=2",
        "-cp", f"{toolchain / 'remapper.jar'}:{classpath}", (toolchain / "remapper-main.txt").read_text().strip(),
        "--in-jar", str(development), "--out-jar", str(candidate),
        "--srg-in", str(toolchain / "runtime.tsrg"), "--live",
    ], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if remapped.returncode or not candidate.is_file():
        raise BuildProblem("Forge's runtime remapping step failed.", failed=True)
    if not 0 < candidate.stat().st_size <= CANDIDATE_CAP:
        raise BuildProblem("The resulting JAR exceeds the download size limit.", failed=True)
    with ZipFile(candidate) as jar:
        if "META-INF/mods.toml" not in jar.namelist() or not any(name.endswith(".class") for name in jar.namelist()):
            raise BuildProblem("The remapped JAR is missing Forge metadata or classes.", failed=True)
    return candidate.read_bytes()


def build_result(response: bytes) -> tuple[Literal["passed", "not_run", "failed"], str, bytes | None]:
    if response.startswith(b"JPK\x03\x04") and len(response) <= CANDIDATE_CAP + 1:
        return "passed", "The Java 16 mod JAR was built and remapped for Forge 37.1.1.", response[1:]
    if response.startswith(b"E") and len(response) <= 2048:
        try:
            result = json.loads(response[1:])
        except (ValueError, RecursionError):
            raise RuntimeError("builder_unavailable") from None
        if isinstance(result, dict) and isinstance(result.get("detail"), str):
            status = result.get("status")
            if status in ("not_run", "failed"):
                return status, result["detail"], None
    raise RuntimeError("builder_unavailable")


def cli() -> None:
    from argparse import ArgumentParser
    from hashlib import sha256
    import os
    from .launcher import run_candidate

    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--reviewed", action="store_true", help="Confirm rights, required notices and the official 1.17.1 release check.")
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if not args.reviewed:
        parser.error("Review the source and check official 1.17.1 releases before using --reviewed.")
    if args.output.suffix.lower() != ".jar" or args.output.exists():
        parser.error("Choose a new output path ending in .jar.")
    try:
        with args.source.open("rb") as stream:
            data = stream.read(INPUT_CAP + 1)
        if len(data) > INPUT_CAP:
            parser.error("The source ZIP exceeds the 32 MiB intake limit.")
        status, detail, output = build_result(run_candidate(data, local=True))
        if output is None:
            parser.exit(1, f"Build {status.replace('_', ' ')}. {detail}\n")
        with NamedTemporaryFile(dir=args.output.parent) as stream:
            stream.write(output)
            stream.flush()
            os.link(stream.name, args.output)
    except (RuntimeError, OSError, subprocess.SubprocessError) as error:
        parser.exit(1, f"Candidate build could not finish ({error}).\n")
    print(f"Private candidate JAR saved to {args.output}.")
    print(f"SHA-256 {sha256(output).hexdigest()}")
    print("Build passed. Game test not run.")


def container_main() -> None:
    data = sys.stdin.buffer.read(INPUT_CAP + 1)
    try:
        if len(data) > INPUT_CAP:
            raise BuildProblem("The ZIP exceeds the source upload size limit.")
        with TemporaryDirectory(dir="/tmp") as directory:
            output = build(data, Path(directory))
    except BuildProblem as error:
        detail = {"status": "failed" if error.failed else "not_run", "detail": str(error)}
    except (InvalidArchive, BadZipFile, ZlibError, EOFError, UnicodeError, FileExistsError, IsADirectoryError, NotADirectoryError):
        detail = {"status": "not_run", "detail": "The ZIP contains invalid or conflicting archive entries."}
    except OSError as error:
        if error.errno == ENOSPC:
            detail = {"status": "failed", "detail": "The build exceeded the temporary storage limit."}
        elif error.errno == ENAMETOOLONG:
            detail = {"status": "not_run", "detail": "A source or resource filename is too long for the build filesystem."}
        else:
            raise
    else:
        sys.stdout.buffer.write(b"J" + output)
        return
    sys.stdout.buffer.write(b"E" + json.dumps(detail).encode())


if __name__ == "__main__":
    if __package__:
        cli()
    else:
        container_main()
