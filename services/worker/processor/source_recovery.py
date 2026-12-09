"""Recover a private source review ZIP from an authorized Forge JAR."""
from io import BytesIO
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile
from zlib import error as ZlibError

if __package__:
    from .archive import INPUT_CAP, MAX_METADATA, InvalidArchive, check_central_directory, checked_entries
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from archive import INPUT_CAP, MAX_METADATA, InvalidArchive, check_central_directory, checked_entries

FORGE_MANIFEST = "META-INF/mods.toml"
NOTICE_NAME = re.compile(r"(licen[cs]e|copying|copyright|notice)([-_][\w.-]+|\.(txt|md|rst))?", re.IGNORECASE)
RECOVERY_CAP = 16 * 1024 * 1024


def stage_input(data: bytes, classes: Path) -> dict[str, bytes]:
    check_central_directory(data)
    resources = {}
    count = 0
    with ZipFile(BytesIO(data)) as jar, ZipFile(classes, "w", ZIP_DEFLATED) as bytecode:
        for entry in checked_entries(jar):
            name = entry.filename
            if not entry.is_dir() and name.endswith(".class") and not name.startswith("META-INF/"):
                bytecode.writestr(name, jar.read(entry))
                count += 1
            elif not entry.is_dir() and (name in (FORGE_MANIFEST, "pack.mcmeta") or NOTICE_NAME.fullmatch(name)):
                if entry.file_size > MAX_METADATA:
                    raise InvalidArchive("metadata_size_limit")
                path = f"src/main/resources/{name}" if name in (FORGE_MANIFEST, "pack.mcmeta") else name
                resources[path] = jar.read(entry)
    if f"src/main/resources/{FORGE_MANIFEST}" not in resources or count == 0:
        raise InvalidArchive("forge_manifest_or_classes_missing")
    return resources


def recover(data: bytes, work: Path) -> bytes:
    classes = work / "classes.jar"
    resources = stage_input(data, classes)
    decompiled = work / "decompiled.jar"
    process = subprocess.run([
        "/opt/java/openjdk/bin/java", "-Xmx768m", "-XX:ActiveProcessorCount=2",
        "-jar", "/recovery/vineflower.jar", "--file", "--thread-count=2", "--log-level=warn",
        str(classes), str(decompiled),
    ], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=235)
    if process.returncode or not decompiled.is_file() or not 0 < decompiled.stat().st_size <= RECOVERY_CAP:
        raise InvalidArchive("decompilation_failed")
    source_zip = work / "source.zip"
    count = 0
    with ZipFile(decompiled) as generated, ZipFile(source_zip, "w", ZIP_DEFLATED) as result:
        for entry in checked_entries(generated):
            if not entry.is_dir() and entry.filename.endswith(".java"):
                result.writestr(f"src/main/java/{entry.filename}", generated.read(entry))
                count += 1
        for name, contents in resources.items():
            result.writestr(name, contents)
    if count == 0 or source_zip.stat().st_size > RECOVERY_CAP:
        raise InvalidArchive("recovered_source_missing_or_too_large")
    return source_zip.read_bytes()


def cli() -> None:
    from argparse import ArgumentParser
    from .launcher import run_container

    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--authorized", action="store_true", help="Confirm authorization to recover this JAR's source.")
    parser.add_argument("jar", type=Path)
    parser.add_argument("output", type=Path)
    arguments = parser.parse_args()
    if not arguments.authorized:
        parser.error("Confirm authorization with --authorized before recovering source.")
    try:
        with arguments.jar.open("rb") as stream:
            data = stream.read(INPUT_CAP + 1)
        if len(data) > INPUT_CAP:
            parser.error("The JAR exceeds the 32 MiB intake limit.")
        result = run_container(data, [
            "--memory=1280m", "--memory-swap=1280m", "--cpus=2", "--pids-limit=48",
            "--tmpfs=/tmp:rw,nosuid,nodev,noexec,size=224m,mode=1777", "modbackport-source-recovery:local",
        ], timeout=250, output_limit=RECOVERY_CAP + 1, label="com.modbackport.recovery=local")
        if not result.startswith(b"JPK\x03\x04"):
            raise RuntimeError(result[1:].decode("ascii", errors="replace") if result.startswith(b"E") else "invalid_recovery_output")
        descriptor = os.open(arguments.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(result[1:])
    except (ValueError, RuntimeError, OSError, subprocess.SubprocessError) as error:
        parser.exit(1, f"Source recovery failed ({error}).\n")
    print(f"Private source review ZIP saved to {arguments.output}.")


def container_main() -> None:
    data = sys.stdin.buffer.read(INPUT_CAP + 1)
    try:
        if len(data) > INPUT_CAP:
            raise InvalidArchive("archive_size_limit")
        with TemporaryDirectory(dir="/tmp") as directory:
            output = recover(data, Path(directory))
    except InvalidArchive as error:
        sys.stdout.buffer.write(f"E{error}".encode("ascii"))
    except subprocess.TimeoutExpired:
        sys.stdout.buffer.write(b"Edecompilation_timeout")
    except (BadZipFile, ZlibError, OSError, subprocess.SubprocessError):
        sys.stdout.buffer.write(b"Esource_recovery_failed")
    else:
        sys.stdout.buffer.write(b"J" + output)


if __name__ == "__main__":
    if __package__:
        cli()
    else:
        container_main()
