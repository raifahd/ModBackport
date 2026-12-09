import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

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

    def build_index(self):
        sources = {
            "net/minecraft/world/level/Level.java": "package net.minecraft.world.level; public class Level {}",
            "net/minecraftforge/common/MinecraftForge.java": (
                "package net.minecraftforge.common; public class MinecraftForge { public static class Nested {} }"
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
                output.write(file, file.relative_to(classes))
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
