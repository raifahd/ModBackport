"""Check private source against Forge and explicitly pinned local libraries."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from uuid import uuid4

from .archive import INPUT_CAP, OUTPUT_CAP
from .launcher import run_container

LIBRARY_CAP = 32 * 1024 * 1024
LIBRARY_COUNT = 8
DOCKERFILE = Path(__file__).resolve().parents[1] / "LocalSourceCompiler.Dockerfile"


def stage_libraries(specifications: list[str], destination: Path) -> None:
    if len(specifications) > LIBRARY_COUNT:
        raise ValueError(f"Use up to {LIBRARY_COUNT} local libraries.")
    classpath = []
    seen = set()
    for specification in specifications:
        digest, separator, filename = specification.partition("=")
        if not separator or not re.fullmatch(r"[0-9a-fA-F]{64}", digest) or not filename:
            raise ValueError("Use SHA256=/path/to/library.jar for each library.")
        path = Path(filename)
        if path.suffix.lower() != ".jar" or not path.is_file():
            raise ValueError("Each library must be a regular JAR file.")
        with path.open("rb") as stream:
            contents = stream.read(LIBRARY_CAP + 1)
        if len(contents) > LIBRARY_CAP or not contents.startswith(b"PK\x03\x04"):
            raise ValueError(f"Unsupported or oversized library: {path.name}")
        actual = sha256(contents).hexdigest()
        if actual != digest.lower():
            raise ValueError(f"SHA-256 mismatch for {path.name}.")
        if actual in seen:
            continue
        seen.add(actual)
        filename = f"library-{len(classpath)}.jar"
        (destination / filename).write_bytes(contents)
        classpath.append(f"/libraries/{filename}\n")
    (destination / "classpath.txt").write_text("".join(classpath), encoding="ascii")


def compile_source(data: bytes, libraries: list[str]) -> bytes:
    executable = "docker"
    image = f"modbackport-local-compiler:{uuid4().hex}"
    with TemporaryDirectory(prefix="modbackport-local-compiler-") as directory:
        bundle = Path(directory) / "libraries"
        bundle.mkdir()
        stage_libraries(libraries, bundle)
        # Require the prepared local images before handing a trusted-library-only context to Docker.
        subprocess.run([
            executable, "image", "inspect", "modbackport-candidate-builder:local", "modbackport-source-parser:local",
        ], stdout=subprocess.DEVNULL, check=True, timeout=10)
        try:
            subprocess.run([
                executable, "build", "--pull=false", "-f", str(DOCKERFILE), "-t", image, directory,
            ], check=True, timeout=90)
            return run_container(data, [
                "--memory=960m", "--memory-swap=960m", "--cpus=2", "--pids-limit=48",
                "--tmpfs=/tmp:rw,nosuid,nodev,noexec,size=96m,mode=1777", image,
            ], timeout=100, output_limit=OUTPUT_CAP, label="com.modbackport.local-compiler=local")
        finally:
            subprocess.run([executable, "image", "rm", image], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)


def main() -> None:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--library", action="append", default=[], metavar="SHA256=JAR")
    arguments = parser.parse_args()
    try:
        with arguments.source.open("rb") as stream:
            data = stream.read(INPUT_CAP + 1)
        if len(data) > INPUT_CAP:
            raise ValueError("The source ZIP exceeds the intake limit.")
        if arguments.output.exists():
            raise ValueError("Choose a new output file.")
        result = compile_source(data, arguments.library)
        check = json.loads(result)["compile_check"]
        descriptor = os.open(arguments.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(result)
    except (KeyError, ValueError, RuntimeError, OSError, subprocess.SubprocessError) as error:
        parser.exit(1, f"Local compile check could not finish ({error}).\n")
    print(f"Java compile check {check['status']}. Report saved to {arguments.output}.")


if __name__ == "__main__":
    main()
