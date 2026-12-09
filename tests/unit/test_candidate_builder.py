from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from fixtures import archive
from processor.candidate_builder import BuildProblem, stage

ROOT = "reviewed-mod/"
MANIFEST = b"""modLoader = "javafml"
loaderVersion = "[37,38)"
license = "MIT"
[[mods]]
modId = "testmod"
version = "1"
displayName = "Fixture"
[[dependencies.testmod]]
modId = "minecraft"
mandatory = true
versionRange = "[1.17.1]"
"""


def source_zip(manifest=MANIFEST, extra=None):
    return archive({
        ROOT + "src/main/java/example/Mod.java": b"package example; class Mod {}",
        ROOT + "src/main/resources/META-INF/mods.toml": manifest,
        ROOT + "src/main/resources/assets/testmod/text.txt": b"resource",
        ROOT + "build.gradle": b"throw new GradleException('must never run')",
        ROOT + "LICENSE": b"MIT licence text",
        **(extra or {}),
    })


class CandidateSourceTest(unittest.TestCase):
    def stage(self, data):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        return stage(data, Path(directory.name))

    def test_stage_only_selected_inputs(self):
        java, resources = self.stage(source_zip())
        self.assertEqual([path.name for path in java], ["Mod.java"])
        self.assertEqual((resources / "assets/testmod/text.txt").read_bytes(), b"resource")
        self.assertEqual((resources / "LICENSE").read_bytes(), b"MIT licence text")
        self.assertFalse((resources.parent / "build.gradle").exists())

    def test_target_licence_and_dependency_blockers(self):
        for manifest, message in (
            (MANIFEST.replace(b"[37,38)", b"[47,)"), "excludes 37"),
            (MANIFEST.replace(b'license = "MIT"\n', b""), "Declare the licence"),
            (MANIFEST.replace(b'version = "1"', b'version = "${version}"'), "Gradle placeholders"),
            (MANIFEST.replace(b'"minecraft"', b'"externalmod"'), r"external Forge mods \(externalmod\)"),
        ):
            with self.subTest(message=message), self.assertRaisesRegex(BuildProblem, message):
                self.stage(source_zip(manifest))

    def test_names_required_external_mods_with_a_bounded_summary(self):
        entries = [f"library{i:02}" for i in range(10)]
        rows = [f'[[dependencies.testmod]]\nmodId = "{name}"\nmandatory = true\n' for name in reversed(entries)]
        rows += ['[[dependencies.testmod]]\nmodId = "library00"\nmandatory = true\n']
        rows += ['[[dependencies.testmod]]\nmodId = "optionalmod"\nmandatory = false\n']
        manifest = MANIFEST + "".join(rows).encode()
        with self.assertRaises(BuildProblem) as failure:
            self.stage(source_zip(manifest))
        self.assertFalse(failure.exception.failed)
        self.assertIn(f"({', '.join(entries[:8])} and 2 more)", str(failure.exception))
        self.assertNotIn("optionalmod", str(failure.exception))

    def test_module_loader_and_hooks_blockers(self):
        for path, message in (
            ("another/src/main/java/Other.java", "one Forge module"),
            (ROOT + "src/main/resources/fabric.mod.json", "only the Forge module"),
            (ROOT + "src/main/resources/META-INF/accesstransformer.cfg", "custom build"),
            (ROOT + "src/main/resources/example.class", "bundled classes"),
            (ROOT + "src/main/resources/example.mixins.json", "Mixin configuration"),
            (ROOT + "src/main/resources/META-INF/jarjar/metadata.json", "Forge Jar-in-Jar dependencies"),
        ):
            with self.subTest(path=path), self.assertRaisesRegex(BuildProblem, message):
                self.stage(source_zip(extra={path: b"ignored content"}))

    def test_reports_mixin_manifest_and_jarjar_together(self):
        extra = {
            ROOT + "src/main/resources/META-INF/MANIFEST.MF": b"Manifest-Version: 1.0\r\nMixinConfigs: custom.json\r\n\r\n",
            ROOT + "src/main/resources/META-INF/jarjar/metadata.json": b'{"jars": []}',
        }
        with self.assertRaisesRegex(BuildProblem, "Mixin configuration or refmaps and Forge Jar-in-Jar dependencies"):
            self.stage(source_zip(extra=extra))
