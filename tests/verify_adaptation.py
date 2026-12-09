"""Prove a recovered newer API call can become a Forge 1.17.1 candidate."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from candidate_fixture import MANIFEST, NOTICE
from processor.candidate_builder import build_result
from processor.launcher import run_candidate, run_recovery


def original_fixture(directory: Path) -> Path:
    # These compile-only declarations create the newer symbolic reference.
    # The original mod JAR contains only the mod class, manifest and notice.
    types = {
        "net/minecraftforge/fml/common/Mod.java": """
package net.minecraftforge.fml.common;
@java.lang.annotation.Retention(java.lang.annotation.RetentionPolicy.RUNTIME)
public @interface Mod { String value(); }
""",
        "net/minecraft/resources/ResourceLocation.java": """
package net.minecraft.resources;
public class ResourceLocation {
    public static ResourceLocation fromNamespaceAndPath(String namespace, String path) {
        throw new AssertionError("Compile-only fixture API");
    }
}
""",
        "example/AdaptationProbe.java": """
package example;
import net.minecraft.resources.ResourceLocation;
import net.minecraftforge.fml.common.Mod;
@Mod("candidateprobe")
public final class AdaptationProbe {
    public static ResourceLocation key() {
        return ResourceLocation.fromNamespaceAndPath("candidateprobe", "item");
    }
}
""",
    }
    sources = []
    for name, code in types.items():
        source = directory / name
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_text(code)
        sources.append(source)
    classes = directory / "classes"
    subprocess.run(["javac", "--release", "16", "-proc:none", "-d", classes, *sources], check=True, timeout=20)
    original = directory / "original.jar"
    with ZipFile(original, "w") as jar:
        jar.write(classes / "example/AdaptationProbe.class", "example/AdaptationProbe.class")
        jar.writestr("META-INF/mods.toml", MANIFEST)
        jar.writestr("LICENSE.txt", NOTICE)
    return original


def verify(analyzer: Path, fixture_output: Path | None = None) -> None:
    with TemporaryDirectory() as scratch:
        root = Path(scratch)
        original = original_fixture(root)
        recovered = run_recovery(original.read_bytes(), local=True)
        assert recovered.startswith(b"JPK\x03\x04"), recovered[:128]
        source = root / "recovered.zip"
        source.write_bytes(recovered[1:])
        status, detail, candidate = build_result(run_candidate(recovered[1:], local=True))
        assert status == "failed" and candidate is None and "compilation failed" in detail, (status, detail)
        adapted = root / "adapted.zip"
        result = subprocess.run(
            ["java", "-jar", analyzer, "adapt", "--authorized", source, adapted],
            check=True, capture_output=True, text=True, timeout=30,
        )
        changes = json.loads(result.stdout)["changes"]
        assert [(change["file"], change["method"]) for change in changes] == [
            ("src/main/java/example/AdaptationProbe.java", "fromNamespaceAndPath"),
        ], changes
        status, detail, candidate = build_result(run_candidate(adapted.read_bytes(), local=True))
        assert status == "passed" and candidate is not None, (status, detail)
        output = root / "candidate.jar"
        output.write_bytes(candidate)
        with ZipFile(output) as jar:
            assert jar.read("META-INF/mods.toml") == MANIFEST and jar.read("LICENSE.txt") == NOTICE
            contents = jar.read("example/AdaptationProbe.class")
            assert contents[:8] == bytes.fromhex("cafebabe0000003c")
            assert b"<init>" in contents and b"fromNamespaceAndPath" not in contents
        if fixture_output is not None:
            with fixture_output.open("xb") as destination:
                destination.write(original.read_bytes())
    print("Recovered fixture failed before the rewrite and built a Forge 1.17.1 Java 16 candidate after it.")
    print("Game test not run.")


if __name__ == "__main__":
    verify(Path(sys.argv[1]).resolve(), Path(sys.argv[2]) if len(sys.argv) == 3 else None)
