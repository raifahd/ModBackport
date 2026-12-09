"""Check the actual candidate from the disposable builder, without starting Minecraft."""
from io import BytesIO
import json
from pathlib import Path
import re
import sys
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


if __name__ == "__main__":
    from processor.launcher import run_parser

    result = run_parser(candidate_zip(), mode="build")
    assert result.startswith(b"J"), result
    verify_candidate(result[1:])
    pack_metadata = b'{"pack": {"description": "Candidate Probe resources", "pack_format": 7}}'
    custom = run_parser(candidate_zip(pack_metadata), mode="build")
    assert custom.startswith(b"J"), custom
    verify_candidate(custom[1:], pack_metadata)
    if len(sys.argv) == 2:
        with Path(sys.argv[1]).open("xb") as output:
            output.write(result[1:])
    print("Candidate JAR verified: Forge metadata, Java 16 bytecode, runtime mapping, resource and licence.")
    print("Game test not run.")
