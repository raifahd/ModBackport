import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[2]
MAPPED_FORGE = "forge-1.17.1-37.1.1_mapped_official_1.17.1.jar"


class SourceAnalysisTests(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.index = self.root / "types.txt"
        self.classpath = self.root / "classpath.txt"
        self.input = self.root / "source"
        self.input.mkdir()
        classpath = os.getenv("SOURCE_ANALYSIS_CLASSPATH")
        self.command = ["java", "-cp", classpath, "com.modbackport.analysis.Main"] if classpath else [
            "java", "-jar", str(ROOT / "services/source-analysis/target/source-analysis.jar"),
        ]

    def run_tool(self, *args, check=True):
        return subprocess.run([*self.command, *map(str, args)], capture_output=True, text=True, check=check, timeout=20)

    def test_adapt_resource_location_calls_in_a_reviewable_copy(self):
        source = self.root / "original.zip"
        output = self.root / "revised.zip"
        java = br'''package example;
import net.minecraft.resources.ResourceLocation;
class Example {
    ResourceLocation key = ResourceLocation.fromNamespaceAndPath("demo", "item");
    ResourceLocation parsed = net.minecraft.resources.ResourceLocation.parse("demo:other");
    ResourceLocation defaulted = ResourceLocation.withDefaultNamespace("stone");
    ResourceLocation review = ResourceLocation./* Keep me */parse("demo:comment");
    String literal = "ResourceLocation.parse(\"demo:comment\")";
}
'''
        shadowed = b'''package example;
import net.minecraft.resources.ResourceLocation;
class Uncertain {
    ResourceLocation convert(Other ResourceLocation) { return ResourceLocation.parse("demo:test"); }
}
'''
        with ZipFile(source, "w") as archive:
            archive.writestr("src/main/java/Example.java", java)
            archive.writestr("src/main/java/Uncertain.java", shadowed)
            archive.writestr("LICENSE", "fixture notice")
            archive.writestr("src/main/resources/resource.txt", b"resource payload")
        self.assertEqual(self.run_tool("adapt", source, output, check=False).returncode, 2)
        result = json.loads(self.run_tool("adapt", "--authorized", source, output).stdout)
        self.assertEqual({change["method"] for change in result["changes"]},
                         {"fromNamespaceAndPath", "parse", "withDefaultNamespace"})
        with ZipFile(output) as archive:
            reviewed = archive.read("src/main/java/Example.java")
            self.assertIn(b'new ResourceLocation("demo", "item")', reviewed)
            self.assertIn(b'new net.minecraft.resources.ResourceLocation("demo:other")', reviewed)
            self.assertIn(b'new ResourceLocation("minecraft", "stone")', reviewed)
            self.assertIn(b'ResourceLocation./* Keep me */parse', reviewed)
            self.assertIn(br'String literal = "ResourceLocation.parse(\"demo:comment\")";', reviewed)
            self.assertEqual(archive.read("src/main/java/Uncertain.java"), shadowed)
            self.assertEqual(archive.read("LICENSE"), b"fixture notice")
            self.assertEqual(archive.read("src/main/resources/resource.txt"), b"resource payload")
        with ZipFile(source) as archive:
            self.assertEqual(archive.read("src/main/java/Example.java"), java)
        self.assertEqual(self.run_tool("adapt", "--authorized", source, output, check=False).returncode, 1)
        untouched = self.root / "unchanged.zip"
        self.assertEqual(json.loads(self.run_tool("adapt", "--authorized", output, untouched).stdout), {"changes": []})
        self.assertFalse(untouched.exists())

    def test_adapt_rejects_unsafe_archive_without_publishing_a_zip(self):
        source = self.root / "unsafe.zip"
        output = self.root / "revised.zip"
        with ZipFile(source, "w") as archive:
            archive.writestr("Example.java", "class Example {}")
            archive.writestr("../unsafe.txt", "invalid")
        self.assertEqual(self.run_tool("adapt", "--authorized", source, output, check=False).returncode, 1)
        self.assertFalse(output.exists())

    def test_adapt_game_text_resource_ids_and_forge_key_registration(self):
        source, output = self.root / "source.zip", self.root / "adapted.zip"
        path = "src/main/java/Example.java"
        supported = '''import net.minecraft.network.chat.Component;
import net.minecraft.resources.ResourceLocation;
import net.minecraftforge.client.event.RegisterKeyMappingsEvent;
class Example {
    ResourceLocation icon = ResourceLocation.tryBuild(
        "example", /* keep */ "textures/button.png"
    );
    ResourceLocation invalid = ResourceLocation.tryBuild("Invalid", "button");
    Component label = Component.translatable("example.label", Component.literal("label"), Component.empty());
    void register(RegisterKeyMappingsEvent event) {
        if (enabled()) event.register(binding());
    }
}
'''
        unsupported = '''import net.minecraftforge.client.event.RegisterKeyMappingsEvent;
class NeedsReview {
    void configure(RegisterKeyMappingsEvent event) {
        consume(event);
        event.register(binding());
    }
}
'''
        with ZipFile(source, "w") as archive:
            archive.writestr(path, supported)
            archive.writestr("src/main/java/NeedsReview.java", unsupported)
        changes = json.loads(self.run_tool("adapt", "--authorized", source, output).stdout)["changes"]
        self.assertEqual({(change["file"], change["method"]) for change in changes}, {
            (path, method) for method in ("tryBuild", "translatable", "literal", "empty", "registerKeyMappings")
        })
        with ZipFile(output) as archive:
            port = archive.read(path).decode()
            self.assertIn('new ResourceLocation(\n        "example", /* keep */ "textures/button.png"', port)
            self.assertIn('ResourceLocation.tryBuild("Invalid", "button")', port)
            self.assertIn('new net.minecraft.network.chat.TranslatableComponent("example.label", '
                          'new net.minecraft.network.chat.TextComponent("label"), new net.minecraft.network.chat.TextComponent(""))', port)
            self.assertIn("FMLClientSetupEvent event) { event.enqueueWork(() -> {", port)
            self.assertIn("ClientRegistry.registerKeyBinding(binding())", port)
            self.assertNotIn("RegisterKeyMappingsEvent", port)
            self.assertEqual(archive.read("src/main/java/NeedsReview.java").decode(), unsupported)
        untouched = self.root / "unchanged.zip"
        self.assertEqual(json.loads(self.run_tool("adapt", "--authorized", output, untouched).stdout), {"changes": []})

    def test_adapt_only_simple_newer_forge_target_requirements(self):
        source, output = self.root / "source.zip", self.root / "adapted.zip"
        path = "demo/src/main/resources/META-INF/mods.toml"
        manifest = (
            'modLoader = "javafml"\r\n'
            "loaderVersion = '[47,)' # keep this comment\r\n"
            '[[mods]]\r\nmodId = "demo"\r\n'
            '[[dependencies.demo]]\r\nmodId = "minecraft"\r\nmandatory = true\r\nversionRange = "[1.20.1, 1.21)"\r\n'
            '[[dependencies.demo]]\r\nmodId = "forge"\r\nmandatory = true\r\nversionRange = "[47.1.0]"\r\n'
            '[[dependencies.demo]]\r\nmodId = "library"\r\nmandatory = true\r\nversionRange = "[47,)"\r\n'
            '[[dependencies.demo]]\r\nmodId = "forge"\r\nmandatory = false\r\nversionRange = "[47,)"\r\n'
        )
        other = "other/src/main/resources/META-INF/mods.toml"
        ambiguous = manifest.replace("[47,)", "[37,38),[47,)").replace("[1.20.1, 1.21)", "[1.17,1.20)").replace("[47.1.0]", "[47.1.0,46)")
        with ZipFile(source, "w") as archive:
            archive.writestr("demo/src/main/java/Demo.java", "class Demo {}")
            archive.writestr(path, manifest)
            archive.writestr(other, ambiguous)
        result = json.loads(self.run_tool("adapt", "--authorized", source, output).stdout)
        self.assertEqual([(change["file"], change["line"], change["method"]) for change in result["changes"]], [
            (path, 2, "targetJavaFml"), (path, 8, "targetMinecraft"), (path, 12, "targetForge"),
        ])
        with ZipFile(output) as archive:
            self.assertEqual(archive.read(path).decode(), manifest.replace("'[47,)'", "'[37]'")
                             .replace("[1.20.1, 1.21)", "[1.17.1]").replace("[47.1.0]", "[37.1.1]"))
            self.assertEqual(archive.read(other).decode(), ambiguous)
        untouched = self.root / "unchanged.zip"
        self.assertEqual(json.loads(self.run_tool("adapt", "--authorized", output, untouched).stdout), {"changes": []})
        self.assertFalse(untouched.exists())

    def build_index(self):
        sources = {
            "net/minecraft/world/level/Level.java": (
                "package net.minecraft.world.level; public class Level extends ParentLevel {"
                " public int visible; public int getBlock(int offset) { return offset; } }"
            ),
            "net/minecraft/world/level/ParentLevel.java": (
                "package net.minecraft.world.level; public class ParentLevel extends third.party.LibraryParent implements AutoCloseable {"
                " public int inherited; public void close() {} public int getParentBlock(int... offsets) { return 0; } }"
            ),
            "net/minecraftforge/common/MinecraftForge.java": (
                "package net.minecraftforge.common; public class MinecraftForge extends ForgeParent {"
                " public static class Nested {} public static int EVENT_BUS; public static void hook(int count) {} }"
            ),
            "net/minecraftforge/common/ForgeParent.java": (
                "package net.minecraftforge.common; public class ForgeParent {"
                " public static final int INHERITED = 1; public static void log(String... args) {}"
                " public static class ParentNested {} }"
            ),
            "net/minecraftforge/common/Partial.java": (
                "package net.minecraftforge.common; public class Partial extends third.party.Unindexed {}"
            ),
            "third/party/Unindexed.java": "package third.party; public class Unindexed {}",
            "third/party/MustNotRunProcessor.java": """
package third.party;
@javax.annotation.processing.SupportedAnnotationTypes("*")
public class MustNotRunProcessor extends javax.annotation.processing.AbstractProcessor {
    public boolean process(java.util.Set<? extends javax.lang.model.element.TypeElement> annotations,
                           javax.annotation.processing.RoundEnvironment round) {
        throw new AssertionError("Compile checks must disable annotation processors.");
    }
}
""",
            "third/party/LibraryParent.java": (
                "package third.party; public class LibraryParent { public void inheritedLibraryMethod() {} }"
            ),
            "net/minecraftforge/fml/common/Mod.java": (
                "package net.minecraftforge.fml.common; public @interface Mod {}"
            ),
        }
        paths = []
        for name, content in sources.items():
            file = self.root / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(content)
            paths.append(str(file))
        classes = self.root / "classes"
        subprocess.run(["javac", "--release", "16", "-d", str(classes), *paths], check=True, timeout=20)
        jar = self.root / MAPPED_FORGE
        with ZipFile(jar, "w") as output:
            for file in classes.rglob("*.class"):
                if file.name != "Unindexed.class":
                    output.write(file, file.relative_to(classes))
            output.writestr(
                "META-INF/services/javax.annotation.processing.Processor",
                "third.party.MustNotRunProcessor\n",
            )
        self.classpath.write_text(str(jar) + "\n")
        self.run_tool("index", self.classpath, self.index)

    def test_reports_missing_types_with_source_locations(self):
        self.build_index()
        (self.input / "Example.java").write_text("""package example;
import net.minecraft.world.level.Level;
import net.minecraft.future.NewBlock;
import net.minecraftforge.common.MinecraftForge.Nested;
import net.minecraftforge.future.*;
import static net.minecraftforge.future.NewHooks.register;
import third.party.Dependency;
@net.minecraftforge.future.NewAnnotation
class Example {
    Level supported;
    Nested supportedNested;
    net.minecraft.future.NewBlock missing;
    java.util.List<net.minecraft.world.level.Level> generic;
    String text = "net.minecraft.future.IgnoreMe";
    // net.minecraftforge.future.IgnoreMe
}
""")
        report = json.loads(self.run_tool("scan", self.index, self.input).stdout)
        self.assertEqual(report["parsedFiles"], 1)
        self.assertEqual(report["unparsedFiles"], 0)
        self.assertEqual(report["findingCount"], 4)
        self.assertEqual([(f["file"], f["line"], f["symbol"]) for f in report["findings"]], [
            ("Example.java", 3, "net.minecraft.future.NewBlock"),
            ("Example.java", 6, "net.minecraftforge.future.NewHooks"),
            ("Example.java", 8, "net.minecraftforge.future.NewAnnotation"),
            ("Example.java", 12, "net.minecraft.future.NewBlock"),
        ])
        self.assertTrue(all(f["column"] >= 1 for f in report["findings"]))

    def test_rejects_incomplete_target_and_does_not_follow_source_symlinks(self):
        self.classpath.write_text("")
        result = self.run_tool("index", self.classpath, self.index, check=False)
        self.assertEqual(result.returncode, 1)
        self.assertFalse(self.index.exists())
        self.build_index()
        (self.input / "Invalid.java").write_text("class Invalid { @@@ }")
        external = self.root / "Outside.java"
        external.write_text("import net.minecraft.future.NewBlock; class Outside {}")
        (self.input / "Link.java").symlink_to(external)
        report = json.loads(self.run_tool("scan", self.index, self.input).stdout)
        self.assertEqual(report["unparsedFiles"], 1)
        self.assertEqual(report["parsedFiles"], 0)
        self.assertEqual([f["code"] for f in report["findings"]], ["source_parse_failed"])
        self.assertEqual(report["findings"][0]["file"], "Invalid.java")

    def test_reports_missing_static_members_and_counts_arguments(self):
        self.build_index()
        (self.input / "Members.java").write_text("""import net.minecraftforge.common.MinecraftForge;
import net.minecraftforge.common.Partial;
import static net.minecraftforge.common.MinecraftForge.INHERITED;
import static net.minecraftforge.common.MinecraftForge.ParentNested;
import static net.minecraftforge.common.MinecraftForge.removedImport;
class Members {
    void inspect(MinecraftForge value) {
        MinecraftForge.hook(1);
        MinecraftForge.hook();
        MinecraftForge.log();
        MinecraftForge.log("one", "two");
        net.minecraftforge.common.MinecraftForge.removedCall();
        int existing = MinecraftForge.EVENT_BUS;
        int inherited = MinecraftForge.INHERITED;
        int removed = MinecraftForge.REMOVED_FIELD;
        Object nested = MinecraftForge.Nested.class;
        Partial.someMember();
        var inferred = value;
        inferred.anInstanceCall();
    }
}
""")
        report = json.loads(self.run_tool("scan", self.index, self.input).stdout)
        self.assertEqual([(f["line"], f["code"], f["symbol"].split(".")[-1]) for f in report["findings"]], [
            (5, "target_static_import_missing", "removedImport"),
            (9, "target_static_method_missing", "hook"),
            (12, "target_static_method_missing", "removedCall"),
            (15, "target_static_field_or_type_missing", "REMOVED_FIELD"),
            (19, "target_instance_method_missing", "anInstanceCall"),
        ])

    def test_skips_shadowed_owners_and_handles_old_indexes(self):
        self.build_index()
        (self.input / "Shadowed.java").write_text("""import net.minecraftforge.common.MinecraftForge;
class Shadowed {
    void inspect(Object MinecraftForge) {
        MinecraftForge.notAStaticCall();
    }
}
""")
        (self.input / "Unshadowed.java").write_text("""import net.minecraftforge.common.MinecraftForge;
class Unshadowed {
    void inspect() {
        MinecraftForge.missingMethod();
    }
}
""")
        report = json.loads(self.run_tool("scan", self.index, self.input).stdout)
        self.assertEqual([f["file"] for f in report["findings"]], ["Unshadowed.java"])
        self.index.write_text(
            "modbackport-types-v1 minecraft=1.17.1 forge=37.1.1 mappings=official\n"
            "net.minecraft.world.level.Level\n"
            "net.minecraftforge.common.MinecraftForge\n"
            "net.minecraftforge.fml.common.Mod\n"
        )
        old_report = json.loads(self.run_tool("scan", self.index, self.input).stdout)
        self.assertEqual(old_report["findingCount"], 0)

    def test_checks_instances_with_an_explicit_type_and_preserves_inherited_members(self):
        self.build_index()
        (self.input / "Instances.java").write_text("""import net.minecraft.world.level.Level;
import net.minecraftforge.common.Partial;
class Instances {
    void scan(Level level, Partial unknownParent, Level... levels) {
        level.getBlock(1);
        level.getBlock();
        level.getParentBlock(1, 2);
        level.toString();
        level.wait(1, 0);
        level.removedCall();
        int fields = level.visible + level.inherited + level.removedField;
        new net.minecraft.world.level.Level().removedConstructionCall();
        ((Level) getOther()).removedCastCall();
        unknownParent.someMember();
        levels.clone();
        Runnable lambda = () -> level.unknownInsideLambda();
        Level local = level;
        local.unknownLocal();
    }
    Object getOther() { return null; }
}
""")
        report = json.loads(self.run_tool("scan", self.index, self.input).stdout)
        self.assertEqual([(f["line"], f["code"], f["symbol"].split(".")[-1]) for f in report["findings"]], [
            (6, "target_instance_method_missing", "getBlock"),
            (10, "target_instance_method_missing", "removedCall"),
            (11, "target_instance_field_missing", "removedField"),
            (12, "target_instance_method_missing", "removedConstructionCall"),
            (13, "target_instance_method_missing", "removedCastCall"),
            (18, "target_instance_method_missing", "unknownLocal"),
        ])
        catalog = json.loads(self.index.read_text())
        catalog["version"] = 2
        del catalog["types"]["java.lang.Object"]
        for type_members in catalog["types"].values():
            del type_members["instanceFields"]
            del type_members["instanceMethods"]
        self.index.write_text(json.dumps(catalog))
        report = json.loads(self.run_tool("scan", self.index, self.input).stdout)
        self.assertEqual(report["findingCount"], 0)
        self.assertTrue(any("does not support instance" in line for line in report["limitations"]))

    def test_scans_a_source_zip_in_place_and_ignores_build_files(self):
        self.build_index()
        archive = self.root / "source.zip"
        java = "import net.minecraft.world.level.Level;\nclass Example { void check(Level level) { level.removedCall(); } }"
        source_path = "project/src/main/java/Example.java"
        with ZipFile(archive, "w", ZIP_DEFLATED) as output:
            output.writestr("project/", b"")
            output.writestr(source_path, java)
            output.writestr("project/build.gradle", "this must never run")
            output.writestr("project/nested.zip", b"not analyzed")
        report = json.loads(self.run_tool("scan", self.index, archive).stdout)
        file = self.input / source_path
        file.parent.mkdir(parents=True)
        file.write_text(java)
        from_directory = json.loads(self.run_tool("scan", self.index, self.input).stdout)
        self.assertEqual(report, from_directory)
        self.assertEqual(report["parsedFiles"], 1)
        self.assertEqual(report["findings"][0]["file"], source_path)
        self.assertEqual(report["findings"][0]["line"], 2)
        self.assertFalse((self.root / "project").exists())

    def test_rejects_unsafe_duplicate_or_excessively_compressed_archives(self):
        self.build_index()
        archive = self.root / "source.zip"
        cases = (
            ([("../Escape.java", b"class Escape {}")], "unsafe or duplicate"),
            ([("pkg/Mod.java", b"class Mod {}"), ("pkg/mod.java", b"class mod {}")], "unsafe or duplicate"),
            ([("Compressed.java", b" " * (2 * 1024 * 1024))], "expansion limit"),
        )
        for files, error in cases:
            with self.subTest(path=files[0][0]):
                with ZipFile(archive, "w", ZIP_DEFLATED) as output:
                    for name, content in files:
                        output.writestr(name, content)
                result = self.run_tool("scan", self.index, archive, check=False)
                self.assertEqual(result.returncode, 1)
                self.assertIn(error, result.stderr)
                self.assertEqual(result.stdout, "")

    def test_source_zip_size_and_entry_limits(self):
        self.build_index()
        archive = self.root / "source.zip"
        with archive.open("wb") as output:
            output.truncate(32 * 1024 * 1024 + 1)
        too_large = self.run_tool("scan", self.index, archive, check=False)
        self.assertEqual(too_large.returncode, 1)
        self.assertIn("exceeds 32 MiB", too_large.stderr)
        with ZipFile(archive, "w") as output:
            for number in range(12001):
                output.writestr(f"resources/data{number}.txt", b"")
        too_many = self.run_tool("scan", self.index, archive, check=False)
        self.assertEqual(too_many.returncode, 1)
        self.assertIn("too many entries", too_many.stderr)

    def test_worker_reads_source_from_stdin(self):
        self.build_index()
        archive = self.root / "source.zip"
        with ZipFile(archive, "w") as output:
            output.writestr("pkg/Probe.java", "import net.minecraft.world.level.Level; class Probe { void check(Level level) { level.removedCall(); } }")
        worker = [*self.command, "scan-stdin", str(self.index)]
        result = subprocess.run(worker, input=archive.read_bytes(), capture_output=True, check=True, timeout=20)
        envelope = json.loads(result.stdout)
        report = envelope["source_analysis"]
        self.assertEqual(report["parsedFiles"], 1)
        self.assertEqual(report["findings"][0]["file"], "pkg/Probe.java")
        self.assertEqual(report["findings"][0]["code"], "target_instance_method_missing")
        malformed = subprocess.run(worker, input=b"not a zip", capture_output=True, check=True, timeout=20)
        self.assertEqual(json.loads(malformed.stdout), {"invalid": "invalid_source_archive"})

    def test_resolves_local_types_by_scope_and_skips_unknown_initializers(self):
        self.build_index()
        (self.input / "Local.java").write_text("""import net.minecraft.world.level.Level;
class Local {
    Object outside;
    void inspect(Level input, java.util.List<Level> levels) {
        outside.toString();
        Level local = input;
        var fromCast = (Level) outside;
        var constructed = new Level();
        var alias = constructed;
        local.removed();
        fromCast.removed();
        alias.removed();
        alias.getBlock(1);
        alias.inheritedLibraryMethod();
        alias.close();
        for (Level level : levels) {
            level.missingInForEach();
        }
        for (Level loop = input; loop != null; loop = null) {
            loop.missingInFor();
        }
        {
            Object sibling = new Object();
            sibling.toString();
        }
        {
            Level sibling = input;
            sibling.missingInSibling();
        }
        var unresolved = factory();
        unresolved.someMember();
        Runnable capture = () -> alias.skippedCapture();
        outside.toString();
    }
    Object factory() { return null; }
}
""")
        report = json.loads(self.run_tool("scan", self.index, self.input).stdout)
        self.assertEqual([(f["line"], f["symbol"].split(".")[-1]) for f in report["findings"]], [
            (10, "removed"),
            (11, "removed"),
            (12, "removed"),
            (17, "missingInForEach"),
            (20, "missingInFor"),
            (28, "missingInSibling"),
        ])
        self.assertTrue(all(f["code"] == "target_instance_method_missing" for f in report["findings"]))

    def test_reports_declared_dependencies_and_licence_evidence(self):
        self.build_index()
        source_zip = self.root / "project.zip"
        manifest = """modLoader = "javafml"
loaderVersion = "[47,)"
license = "All Rights Reserved"
[[mods]]
modId = "dragons"
[[dependencies.dragons]]
modId = "faunaengine"
mandatory = true
versionRange = "[1.3,)"
[[dependencies.dragons]]
modId = "optionalmod"
mandatory = false
"""
        valid = "project/src/main/resources/META-INF/mods.toml"
        malformed = "other/META-INF/neoforge.mods.toml"
        with ZipFile(source_zip, "w") as output:
            output.writestr("project/src/main/java/Mod.java", "class Mod {}")
            output.writestr(valid, manifest)
            output.writestr(malformed, "[[broken")
            output.writestr("project/LICENSE.md", "licence body stays private")
        result = self.run_tool("scan", self.index, source_zip)
        report = json.loads(result.stdout)
        summary = {finding["code"]: (finding["file"], finding["symbol"]) for finding in report["findings"]}
        self.assertEqual(summary, {
            "source_manifest_unreadable": (malformed, ""),
            "source_licence_file": ("project/LICENSE.md", ""),
            "source_loader_detected": (valid, "forge"),
            "source_licence_declaration": (valid, "All Rights Reserved"),
            "source_dependency_required": (valid, "dragons → faunaengine [1.3,)"),
            "source_dependency_optional": (valid, "dragons → optionalmod"),
        })
        self.assertNotIn("licence body stays private", result.stdout)
        self.assertEqual(report["parsedFiles"], 1)

    def test_recognizes_multiple_loader_modules(self):
        self.build_index()
        source_zip = self.root / "workspace.zip"
        manifests = {
            "forge/src/main/resources/META-INF/mods.toml": (
                'modLoader="javafml"\nloaderVersion="[37,)"\n[[dependencies.example]]\n'
                'modId="minecraft"\nmandatory=true\nversionRange="[1.17.1]"\n'
            ),
            "neo/src/main/resources/META-INF/mods.toml": (
                'modLoader="javafml"\n[[dependencies.example]]\nmodId="neoforge"\n'
                'type="required"\nversionRange="[21,)"\n'
            ),
            "fabric/src/main/resources/fabric.mod.json": json.dumps({
                "id": "example_fabric",
                "license": ["MIT", "Apache-2.0"],
                "depends": {"minecraft": [">=1.19", "1.20"], "fabric-api": "*"},
                "suggests": {"extras": ">=2"},
            }),
            "quilt/src/main/resources/quilt.mod.json": json.dumps({"quilt_loader": {"id": "example_quilt"}}),
        }
        with ZipFile(source_zip, "w") as output:
            output.writestr("common/src/main/java/Example.java", "class Example {}")
            for path, content in manifests.items():
                output.writestr(path, content)
        result = json.loads(self.run_tool("scan", self.index, source_zip).stdout)
        detected = {finding["file"]: finding["symbol"] for finding in result["findings"] if finding["code"] == "source_loader_detected"}
        for module, path in zip(("forge", "neoforge", "fabric", "quilt"), manifests):
            self.assertEqual(detected[path], module)
        declarations = {(item["loader"], item["id"], item["required"]): item["constraint"] for item in result["declarations"]}
        self.assertEqual(declarations[("forge", "javafml", True)], "[37,)")
        self.assertEqual(declarations[("forge", "minecraft", True)], "[1.17.1]")
        self.assertEqual(declarations[("fabric", "minecraft", True)], ">=1.19 || 1.20")
        self.assertEqual(declarations[("fabric", "extras", False)], ">=2")
        self.assertEqual(declarations[("neoforge", "neoforge", True)], "[21,)")

    def test_compile_check_compiles_main_java_without_running_the_build_script(self):
        self.build_index()
        bundle = self.root / "source.zip"
        source = "import net.minecraft.world.level.Level; class Probe { int check(Level level) { return level.getBlock(1); } }"
        with ZipFile(bundle, "w") as output:
            output.writestr("project/src/main/java/Probe.java", source)
            output.writestr("project/src/test/java/Broken.java", "this is not valid Java")
            output.writestr("project/build.gradle", "throw new RuntimeException('build scripts must stay untouched')")
        report = json.loads(self.run_tool("compile", self.classpath, bundle).stdout)
        self.assertEqual((report["status"], report["files"], report["errors"]), ("passed", 1, 0))
        self.assertFalse(list(self.root.glob("Probe.class")))
        with ZipFile(bundle, "w") as output:
            output.writestr("project/src/main/java/Probe.java", source.replace("getBlock", "missingBlock"))
        worker = [*self.command, "compile-stdin", str(self.classpath)]
        result = subprocess.run(worker, input=bundle.read_bytes(), capture_output=True, check=True, timeout=20)
        failure = json.loads(result.stdout)["compile_check"]
        self.assertEqual(failure["status"], "failed")
        self.assertEqual(failure["errors"], 1)
        self.assertEqual(failure["diagnostics"][0]["file"], "project/src/main/java/Probe.java")
        self.assertIn("missingBlock", failure["diagnostics"][0]["message"])

    def test_compile_check_does_not_claim_support_for_multiple_modules(self):
        self.build_index()
        bundle = self.root / "multi.zip"
        with ZipFile(bundle, "w") as output:
            output.writestr("one/src/main/java/First.java", "class First {}")
            output.writestr("two/src/main/java/Second.java", "class Second {}")
        result = json.loads(self.run_tool("compile", self.classpath, bundle).stdout)
        self.assertEqual(result["status"], "not_run")
        self.assertIn("Several main Java", result["detail"])
