"""Reviewed Java Forge project for the offline candidate build checks."""
from fixtures import archive

JAVA = b"""package example;
import net.minecraft.core.Vec3i;
import net.minecraftforge.fml.common.Mod;
@Mod("candidateprobe")
public final class CandidateProbe {
    public static int getCoordinate(Vec3i point) { return point.getX(); }
}
"""
MANIFEST = b"""modLoader = "javafml"
loaderVersion = "[37,38)"
license = "MIT"
[[mods]]
modId = "candidateprobe"
version = "1.0"
displayName = "Candidate Probe"
[[dependencies.candidateprobe]]
modId = "minecraft"
mandatory = true
versionRange = "[1.17.1]"
ordering = "NONE"
side = "BOTH"
[[dependencies.candidateprobe]]
modId = "forge"
mandatory = true
versionRange = "[37.1.1]"
ordering = "NONE"
side = "BOTH"
"""
NOTICE = b"""MIT License

Copyright (c) 2026 ModBackport contributors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""
RESOURCE = b"candidate test resource\n"


def candidate_zip(pack_metadata: bytes | None = None, *, manifest: bytes = MANIFEST, java: bytes = JAVA):
    root = "candidate-probe/"
    entries = {
        root + "src/main/java/example/CandidateProbe.java": java,
        root + "src/main/resources/META-INF/mods.toml": manifest,
        root + "src/main/resources/assets/candidateprobe/test.txt": RESOURCE,
        root + "LICENSE.txt": NOTICE,
        root + "build.gradle": b'throw new GradleException("Uploaded scripts must not run")',
        root + "gradlew": b"#!/bin/sh\nexit 91\n",
    }
    if pack_metadata is not None:
        entries[root + "src/main/resources/pack.mcmeta"] = pack_metadata
    return archive(entries)
