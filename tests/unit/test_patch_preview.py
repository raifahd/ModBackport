from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

from fixtures import archive
from processor.archive import InvalidArchive
from processor.patch_preview import make_patch, read_sources


class PatchPreviewTests(unittest.TestCase):
    def test_patch_applies_to_original_source_without_touching_ignored_files(self):
        original = {
            "src/main/java/With Space.java": b"class Original {\n}\n",
            "src/main/java/Removed.java": b"class Removed {}",
            "src/main/resources/META-INF/mods.toml": b"version = '1'\n",
        }
        revised = {
            "src/main/java/With Space.java": b"class Revised {\n}",
            "src/main/java/New.java": b"class New {}\n",
            "src/main/resources/META-INF/mods.toml": b"version = '2'\n",
        }
        before = archive({**{"old/" + name: body for name, body in original.items()}, "old/build.gradle": b"old file"})
        after = archive({**{"new/" + name: body for name, body in revised.items()}, "new/build.gradle": b"change ignored"})
        patch = make_patch(read_sources(before), read_sources(after))
        self.assertNotIn(b"build.gradle", patch)
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, contents in original.items():
                file = root / name
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_bytes(contents)
            subprocess.run(["git", "apply", "--check", "-"], input=patch, cwd=root, check=True)
            subprocess.run(["git", "apply", "-"], input=patch, cwd=root, check=True)
            self.assertEqual({str(path.relative_to(root)): path.read_bytes() for path in root.rglob("*") if path.is_file()}, revised)

    def test_rejects_unsupported_or_unsafe_source_paths(self):
        with self.assertRaises(InvalidArchive):
            read_sources(archive({"../Outside.java": b"class Outside {}"}))
        with self.assertRaises(InvalidArchive):
            read_sources(archive({"Icon.png": b"image data"}))
