"""Check the actual candidate from the disposable builder, without starting Minecraft."""
from io import BytesIO
import json
from pathlib import Path
import re
from stat import S_IMODE
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from candidate_fixture import MANIFEST, NOTICE, RESOURCE, candidate_zip


def verify_candidate(data: bytes, pack_metadata: bytes | None = None) -> None:
    with ZipFile(BytesIO(data)) as jar:
        assert jar.testzip() is None
        assert jar.read("META-INF/mods.toml") == MANIFEST
        assert jar.read("assets/candidateprobe/test.txt") == RESOURCE
        assert jar.read("LICENSE.txt") == NOTICE
        metadata = jar.read("pack.mcmeta")
        if pack_metadata is None:
            assert json.loads(metadata)["pack"] == {"description": "Mod resources", "pack_format": 7}
        else:
            assert metadata == pack_metadata
        assert {"gradlew", "build.gradle"}.isdisjoint(jar.namelist())
        contents = jar.read("example/CandidateProbe.class")
        assert contents[:8] == bytes.fromhex("cafebabe0000003c"), "Expected a regular Java 16 class file"
        assert b"Lnet/minecraftforge/fml/common/Mod;" in contents
        assert b"candidateprobe" in contents
        assert b"getX" not in contents and re.search(rb"m_\d+_", contents), "Minecraft method was not remapped"


def verify_local_candidate() -> bytes:
    with TemporaryDirectory() as directory:
        source = Path(directory) / "source.zip"
        source.write_bytes(candidate_zip())
        output = Path(directory) / "candidate.jar"
        command = [sys.executable, "-m", "processor.candidate_builder"]
        rejected = subprocess.run([*command, str(source), str(output)], capture_output=True, timeout=5)
        assert rejected.returncode == 2 and not output.exists()
        reviewed = [*command, "--reviewed", str(source), str(output)]
        subprocess.run(reviewed, check=True, timeout=65)
        result = output.read_bytes()
        assert S_IMODE(output.stat().st_mode) == 0o600
        rejected = subprocess.run(reviewed, capture_output=True, timeout=5)
        assert rejected.returncode == 2 and output.read_bytes() == result
        return result


if __name__ == "__main__":
    from processor.launcher import run_parser

    result = verify_local_candidate()
    verify_candidate(result)
    pack_metadata = b'{"pack": {"description": "Candidate Probe resources", "pack_format": 7}}'
    custom = run_parser(candidate_zip(pack_metadata), mode="build")
    assert custom.startswith(b"J"), custom
    verify_candidate(custom[1:], pack_metadata)
    if len(sys.argv) == 2:
        # A recovery-to-build fixture must work before any Minecraft API names are restored.
        plain_source = b"""package example;
import net.minecraftforge.fml.common.Mod;
@Mod("candidateprobe")
public final class CandidateProbe {
    public static int getCoordinate() { return 17; }
}
"""
        recovered_fixture = run_parser(candidate_zip(java=plain_source), mode="build")
        assert recovered_fixture.startswith(b"JPK\x03\x04"), recovered_fixture
        with Path(sys.argv[1]).open("xb") as output:
            output.write(recovered_fixture[1:])
    print("Candidate JAR verified: Forge metadata, Java 16 bytecode, runtime mapping, resource and licence.")
    print("Game test not run.")
