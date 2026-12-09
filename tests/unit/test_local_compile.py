from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from fixtures import archive
from processor.local_compile import stage_libraries


class LocalCompileTests(unittest.TestCase):
    def test_stages_pinned_library_once(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            data = archive({"example/Library.class": b"class bytes"})
            library = root / "library.jar"
            library.write_bytes(data)
            specification = f"{sha256(data).hexdigest()}={library}"
            stage_libraries([specification, specification], root)
            self.assertEqual((root / "classpath.txt").read_text(), "/libraries/library-0.jar\n")
            self.assertEqual((root / "library-0.jar").read_bytes(), data)

    def test_rejects_a_mismatched_digest_before_staging(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            library = root / "library.jar"
            library.write_bytes(archive({"example/Library.class": b"class bytes"}))
            with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                stage_libraries([f"{'0' * 64}={library}"], root)
            self.assertFalse((root / "classpath.txt").exists())
