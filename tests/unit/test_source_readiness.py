import unittest

from processor.source_readiness import assess_dependency, loader_readiness


class SourceReadinessTests(unittest.TestCase):
    def assess(self, identifier, constraint, required=True, loader="forge"):
        return assess_dependency(loader, identifier, constraint, required=required, minecraft="1.17.1", forge="37.1.1")

    def test_forge_platform_ranges(self):
        for identifier, constraint, expected in [
            ("minecraft", "[1.17.1,1.18)", None),
            ("minecraft", "[1.20.1,1.21)", "source_target_excluded"),
            ("forge", "[37.1.1,38)", None),
            ("forge", "[47.4.0,)", "source_target_excluded"),
            ("javafml", "[37,38)", None),
            ("javafml", "[47,)", "source_target_excluded"),
            ("forge", "${forge_range}", "source_target_unresolved"),
            ("minecraft", "[1.17.1-rc1,1.18)", "source_target_unresolved"),
            ("forge", "", "source_target_unresolved"),
        ]:
            with self.subTest(identifier=identifier, constraint=constraint):
                result = self.assess(identifier, constraint)
                self.assertEqual(result[0] if result else None, expected)

    def test_optional_and_unresolved_dependencies(self):
        self.assertIsNone(self.assess("minecraft", "[1.20.1]", required=False))
        self.assertIsNone(self.assess("minecraft", ">=1.20", loader="fabric"))
        code, message = self.assess("librarymod", "[2.0,)")
        self.assertEqual(code, "source_dependency_needs_release")
        self.assertIn("librarymod [2.0,)", message)
        self.assertIsNone(self.assess("librarymod", "[2.0,)", required=False))

    def test_loader_readiness_preserves_multiloader_uncertainty(self):
        self.assertIsNone(loader_readiness({"forge"}))
        self.assertEqual(loader_readiness(set())[0], "source_loader_unknown")
        self.assertEqual(loader_readiness({"fabric"})[0], "source_loader_migration")
        self.assertEqual(loader_readiness({"quilt"})[0], "source_loader_migration")
        self.assertEqual(loader_readiness({"neoforge"})[0], "source_loader_migration")
        code, message = loader_readiness({"forge", "fabric"})
        self.assertEqual(code, "source_loader_multiple")
        self.assertIn("Forge source set", message)
