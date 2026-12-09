from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from fixtures import archive
from processor.archive import InvalidArchive
from processor.source_recovery import stage_input


class RecoveryTests(unittest.TestCase):
    def test_stages_only_root_classes_and_small_review_metadata(self):
        data = archive({
            "example/Mod.class": b"class bytes",
            "META-INF/versions/17/example/Mod.class": b"alternate bytes",
            "META-INF/mods.toml": b"forge metadata",
            "pack.mcmeta": b"pack metadata",
            "LICENSE.txt": b"licence notice",
            "assets/example/dragon.png": b"texture",
            "assets/example/library.jar": b"nested archive",
            "build.gradle": b"uploaded build script",
        })
        with TemporaryDirectory() as directory:
            path = Path(directory) / "classes.jar"
            metadata = stage_input(data, path)
            with ZipFile(path) as classes:
                self.assertEqual(classes.namelist(), ["example/Mod.class"])
                self.assertEqual(classes.read("example/Mod.class"), b"class bytes")
        self.assertEqual(metadata, {
            "src/main/resources/META-INF/mods.toml": b"forge metadata",
            "src/main/resources/pack.mcmeta": b"pack metadata",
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
