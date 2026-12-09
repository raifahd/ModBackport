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

RESOURCES = {
    "assets/candidateprobe/lang/en_us.json": b'{"item.candidateprobe.item":"Candidate item"}',
    "data/candidateprobe/tags/items/probe.json": b'{"replace":false,"values":["minecraft:stone"]}',
}
MANIFEST_PATH = "META-INF/mods.toml"
NEWER_MANIFEST = (MANIFEST.replace(b"[37,38)", b"[47,)").replace(b"[1.17.1]", b"[1.20.1]")
                  .replace(b"[37.1.1]", b"[47.1.0,)"))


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
    public static ResourceLocation tryBuild(String namespace, String path) {
        throw new AssertionError("Compile-only fixture API");
    }
}
""",
        "net/minecraft/network/chat/Component.java": """
package net.minecraft.network.chat;
public interface Component {
    static Component translatable(String key, Object... args) { throw new AssertionError(); }
    static Component literal(String text) { throw new AssertionError(); }
    static Component empty() { throw new AssertionError(); }
}
""",
        "net/minecraft/client/KeyMapping.java": """
package net.minecraft.client;
public class KeyMapping {}
""",
        "net/minecraftforge/client/event/RegisterKeyMappingsEvent.java": """
package net.minecraftforge.client.event;
import net.minecraft.client.KeyMapping;
public class RegisterKeyMappingsEvent {
    public void register(KeyMapping mapping) { throw new AssertionError(); }
}
""",
        "net/minecraftforge/eventbus/api/IEventBus.java": """
package net.minecraftforge.eventbus.api;
public interface IEventBus {
    <T> void addListener(java.util.function.Consumer<T> listener);
}
""",
        "net/minecraftforge/fml/javafmlmod/FMLJavaModLoadingContext.java": """
package net.minecraftforge.fml.javafmlmod;
import net.minecraftforge.eventbus.api.IEventBus;
public class FMLJavaModLoadingContext {
    public static FMLJavaModLoadingContext get() { throw new AssertionError(); }
    public IEventBus getModEventBus() { throw new AssertionError(); }
}
""",
        "example/AdaptationProbe.java": """
package example;
import net.minecraft.client.KeyMapping;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.ResourceLocation;
import net.minecraftforge.client.event.RegisterKeyMappingsEvent;
import net.minecraftforge.fml.common.Mod;
import net.minecraftforge.fml.javafmlmod.FMLJavaModLoadingContext;
@Mod("candidateprobe")
public final class AdaptationProbe {
    public AdaptationProbe() {
        FMLJavaModLoadingContext.get().getModEventBus().addListener(this::registerKeys);
    }
    public static ResourceLocation key() {
        return ResourceLocation.fromNamespaceAndPath("candidateprobe", "item");
    }
    public static ResourceLocation icon() {
        return ResourceLocation.tryBuild("candidateprobe", "textures/gui/icon.png");
    }
    public static Component label() {
        return Component.translatable("item.candidateprobe.item", Component.literal("label"), Component.empty());
    }
    private KeyMapping keyMapping;
    public void registerKeys(RegisterKeyMappingsEvent event) {
        if (keyMapping != null) event.register(keyMapping);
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
        jar.writestr(MANIFEST_PATH, NEWER_MANIFEST)
        jar.writestr("LICENSE.txt", NOTICE)
        for name, data in RESOURCES.items():
            jar.writestr(name, data)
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
        assert status == "not_run" and candidate is None and "JavaFML version range" in detail, (status, detail)
        adapted = root / "adapted.zip"
        result = subprocess.run(
            ["java", "-jar", analyzer, "adapt", "--authorized", source, adapted],
            check=True, capture_output=True, text=True, timeout=30,
        )
        changes = json.loads(result.stdout)["changes"]
        assert [(change["file"], change["method"]) for change in changes] == [
            *(("src/main/java/example/AdaptationProbe.java", rule) for rule in (
                "registerKeyMappings", "empty", "literal", "translatable", "tryBuild", "fromNamespaceAndPath",
            )),
            (f"src/main/resources/{MANIFEST_PATH}", "targetJavaFml"),
            (f"src/main/resources/{MANIFEST_PATH}", "targetMinecraft"),
            (f"src/main/resources/{MANIFEST_PATH}", "targetForge"),
        ], changes
        status, detail, candidate = build_result(run_candidate(adapted.read_bytes(), local=True))
        assert status == "passed" and candidate is not None, (status, detail)
        output = root / "candidate.jar"
        output.write_bytes(candidate)
        with ZipFile(output) as jar:
            assert jar.read(MANIFEST_PATH) == MANIFEST.replace(b"[37,38)", b"[37]")
            assert jar.read("LICENSE.txt") == NOTICE
            for name, data in RESOURCES.items():
                assert jar.read(name) == data
            contents = jar.read("example/AdaptationProbe.class")
            assert contents[:8] == bytes.fromhex("cafebabe0000003c")
            assert b"<init>" in contents and b"fromNamespaceAndPath" not in contents
            assert b"FMLClientSetupEvent" in contents and b"registerKeyBinding" in contents and b"TranslatableComponent" in contents
        if fixture_output is not None:
            with fixture_output.open("xb") as destination:
                destination.write(original.read_bytes())
    print("Recovered fixture built after the rewrite and kept its original game resources.")
    print("Game test not run.")


if __name__ == "__main__":
    verify(Path(sys.argv[1]).resolve(), Path(sys.argv[2]) if len(sys.argv) == 3 else None)
