"""Verify recovered review output for the trusted Candidate Probe fixture."""
import sys
from zipfile import ZipFile

from candidate_fixture import MANIFEST, NOTICE, RESOURCE


with ZipFile(sys.argv[1]) as archive:
    assert archive.testzip() is None
    source = archive.read("src/main/java/example/CandidateProbe.java")
    assert b"class CandidateProbe" in source and b"getCoordinate" in source
    assert archive.read("src/main/resources/META-INF/mods.toml") == MANIFEST
    assert archive.read("src/main/resources/assets/candidateprobe/test.txt") == RESOURCE
    assert archive.read("LICENSE.txt") == NOTICE
    assert not any(name.endswith(".class") for name in archive.namelist())
print("Recovered fixture Java, Forge metadata, game resources and licence notice.")
