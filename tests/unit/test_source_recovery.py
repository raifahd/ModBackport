from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from fixtures import archive
from processor.archive import InvalidArchive
from processor.source_recovery import stage_input


class RecoveryTests(unittest.TestCase):
    def test_stages_classes_metadata_and_game_resources(self):
        data = archive({
            "example/Mod.class": b"class bytes",
            "example/Helper.class": b"class bytes",
            "META-INF/versions/17/example/Mod.class": b"alternate bytes",
            "META-INF/mods.toml": b"forge metadata",
            "META-INF/MANIFEST.MF": b"Manifest-Version: 1.0\r\n\r\n",
            "pack.mcmeta": b"pack metadata",
            "LICENSE.txt": b"licence notice",
            "assets/example/dragon.png": b"texture",
            "assets/example/library.jar": b"nested archive",
            "data/example/recipes/dragon.json": b'{}',
            "data/example/library.ZIP": b"nested archive",
            "data/example/Hidden.class": b"bundled class",
            "build.gradle": b"uploaded build script",
            "resourcepacks/dark_mode/pack.mcmeta": b"extra pack metadata",
            "META-INF/services/example.Helper": b"example.Mod\n",
            "META-INF/services/example.ExternalService": b"example.Mod\n",
        })
        with TemporaryDirectory() as directory:
            path = Path(directory) / "classes.jar"
            metadata = stage_input(data, path)
            with ZipFile(path) as classes:
                self.assertEqual(classes.namelist(), ["example/Mod.class", "example/Helper.class"])
                self.assertEqual(classes.read("example/Mod.class"), b"class bytes")
        self.assertEqual(metadata, {
            "src/main/resources/META-INF/mods.toml": b"forge metadata",
            "src/main/resources/pack.mcmeta": b"pack metadata",
            "src/main/resources/assets/example/dragon.png": b"texture",
            "src/main/resources/data/example/recipes/dragon.json": b'{}',
            "src/main/resources/resourcepacks/dark_mode/pack.mcmeta": b"extra pack metadata",
            "src/main/resources/META-INF/services/example.Helper": b"example.Mod\n",
            "LICENSE.txt": b"licence notice",
        })

    def test_requires_mod_manifest_and_classes(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "classes.jar"
            with self.assertRaisesRegex(InvalidArchive, "mod_manifest_or_classes_missing"):
                stage_input(archive({"example/Mod.class": b"class bytes"}), path)

    def test_retains_loader_metadata_for_a_fabric_jar(self):
        with TemporaryDirectory() as directory:
            data = archive({"example/Mod.class": b"class bytes", "fabric.mod.json": b'{"id":"example"}'})
            metadata = stage_input(data, Path(directory) / "classes.jar")
        self.assertEqual(metadata, {"src/main/resources/fabric.mod.json": b'{"id":"example"}'})

    def test_preserves_runtime_configuration_without_extracting_bundled_jars(self):
        configuration = {
            "META-INF/MANIFEST.MF": b"Manifest-Version: 1.0\r\nMixinConfigs: example.mixins.json\r\n\r\n",
            "example.mixins.json": b'{"required": true}',
            "example.refmap.json": b"{}",
            "META-INF/jarjar/metadata.json": b'{"jars": []}',
            "META-INF/mods.toml": b"forge metadata",
        }
        data = archive({**configuration, "example/Mod.class": b"class bytes", "META-INF/jarjar/library.jar": b"library"})
        with TemporaryDirectory() as directory:
            metadata = stage_input(data, Path(directory) / "classes.jar")
        self.assertEqual(metadata, {f"src/main/resources/{name}": data for name, data in configuration.items()})
