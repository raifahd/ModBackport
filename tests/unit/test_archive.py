import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import fixtures
from processor import archive as parser


class ArchiveTests(unittest.TestCase):
    def test_forge_metadata_and_java_16(self):
        result = parser.inspect(fixtures.archive())
        self.assertEqual(result["loader"], "forge")
        self.assertEqual(result["mods"][0]["id"], "testmod")
        self.assertEqual(result["licences"], ["MIT"])
        self.assertEqual(result["minecraft_constraints"], ["[1.17.1,1.18)"])
        self.assertEqual(result["dependencies"][1]["id"], "forge")
        self.assertEqual(result["class_major_by_location"], {"base": {60: 1}})
        self.assertEqual(result["java_evidence"], "headers_within_java_16")

    def test_modern_loader_markers_and_conflicts(self):
        fabric = b'{"id":"fabricmod","license":"MIT","depends":{"minecraft":["1.20","1.21"]}}'
        neo = fixtures.FORGE.replace(b'"forge"', b'"neoforge"')
        cases = [
            ({"fabric.mod.json": fabric}, "fabric"),
            ({"META-INF/neoforge.mods.toml": neo}, "neoforge"),
            ({"META-INF/mods.toml": neo, "META-INF/MANIFEST.MF": b"Manifest-Version: 1.0"}, "neoforge"),
            ({"META-INF/mods.toml": fixtures.FORGE, "fabric.mod.json": fabric}, "ambiguous"),
            ({"mcmod.info": b'[{"modid":"legacy","mcversion":"1.12.2"}]'}, "forge"),
        ]
        for entries, loader in cases:
            with self.subTest(loader=loader):
                self.assertEqual(parser.inspect(fixtures.archive(entries))["loader"], loader)

    def test_multi_release_java_17_entry_is_separate(self):
        data = fixtures.archive({
            "META-INF/MANIFEST.MF": b"Manifest-Version: 1.0\r\nMulti-Release: true\r\n",
            "Mod.class": fixtures.header(60),
            "META-INF/versions/17/Mod.class": fixtures.header(61),
            "META-INF/jars/module.jar": b"skipped",
        })
        result = parser.inspect(data)
        self.assertEqual(result["highest_class_major"], 61)
        self.assertEqual(result["java_evidence"], "headers_within_java_16")
        self.assertEqual(result["class_major_by_location"]["multi_release/17"], {61: 1})
        self.assertEqual(result["skipped"]["nested_jar"], 1)

    def test_java_17_base_and_eligible_variant(self):
        for path in ("Mod.class", "META-INF/versions/16/Mod.class"):
            result = parser.inspect(fixtures.archive({path: fixtures.header(61), "META-INF/MANIFEST.MF": b"Multi-Release: true"}))
            self.assertEqual(result["java_evidence"], "above_java_16")

    def test_uses_highest_eligible_version_for_each_class(self):
        entries = {
            "META-INF/MANIFEST.MF": b"Multi-Release: true",
            "pkg/Overridden.class": fixtures.header(61),
            "META-INF/versions/16/pkg/Overridden.class": fixtures.header(60),
            "META-INF/versions/17/pkg/Overridden.class": fixtures.header(61),
            "pkg/StillTooNew.class": fixtures.header(61),
            "META-INF/versions/17/pkg/StillTooNew.class": fixtures.header(61),
            "META-INF/versions/11/pkg/OnlyVariant.class": fixtures.header(61),
        }
        result = parser.inspect(fixtures.archive(entries))
        self.assertEqual(result["java_target_headers"], {
            "above_target_count": 2,
            "examples": [
                {"path": "META-INF/versions/11/pkg/OnlyVariant.class", "major": 61},
                {"path": "pkg/StillTooNew.class", "major": 61},
            ],
        })
        entries["META-INF/MANIFEST.MF"] = b"Multi-Release: false"
        result = parser.inspect(fixtures.archive(entries))
        self.assertEqual([entry["path"] for entry in result["java_target_headers"]["examples"]], [
            "pkg/Overridden.class", "pkg/StillTooNew.class",
        ])

    def test_malformed_selected_variant_leaves_java_evidence_unknown(self):
        result = parser.inspect(fixtures.archive({
            "META-INF/MANIFEST.MF": b"Multi-Release: true",
            "Mod.class": fixtures.header(60),
            "META-INF/versions/16/Mod.class": b"invalid",
            "META-INF/versions/16/META-INF/Ignore.class": fixtures.header(61),
        }))
        self.assertEqual(result["java_evidence"], "unknown")
        self.assertEqual(result["malformed_class_headers"], 1)
        self.assertEqual(result["skipped"]["invalid_multi_release_path"], 1)

    def test_java_blocker_samples_are_bounded_and_total_is_retained(self):
        entries = {f"pkg/Class{number:02}.class": fixtures.header(61) for number in range(30)}
        result = parser.inspect(fixtures.archive(entries))
        self.assertEqual(result["java_target_headers"]["above_target_count"], 30)
        self.assertEqual(len(result["java_target_headers"]["examples"]), parser.MAX_BLOCKER_SAMPLES)
        self.assertEqual(result["java_target_headers"]["examples"][0], {"path": "pkg/Class00.class", "major": 61})

    def test_malformed_archive(self):
        with self.assertRaisesRegex(parser.InvalidArchive, "invalid_archive"):
            parser.inspect(fixtures.archive()[:-20])

    def test_unsafe_and_duplicate_paths(self):
        for entries in ({"../escape": b"bad"}, {"Mod.class": b"bad", "mod.class": b"bad"}):
            with self.assertRaisesRegex(parser.InvalidArchive, "unsafe_archive_entry"):
                parser.inspect(fixtures.archive(entries))

    def test_archive_expansion(self):
        with self.assertRaisesRegex(parser.InvalidArchive, "archive_expansion_limit"):
            parser.inspect(fixtures.archive({"oversized": b"a" * (2 * 1024 * 1024)}))

    def test_archive_entry_limit(self):
        with patch.object(parser, "MAX_ENTRIES", 2), self.assertRaisesRegex(parser.InvalidArchive, "archive_entry_limit"):
            parser.inspect(fixtures.archive({"a": b"1", "b": b"2", "c": b"3"}))

    def test_parser_cli_protocol(self):
        script = Path(parser.__file__).with_name("parser_cli.py")
        result = subprocess.run([sys.executable, script], input=fixtures.archive(), capture_output=True, check=True, timeout=5)
        self.assertEqual(json.loads(result.stdout)["metadata"]["loader"], "forge")


if __name__ == "__main__":
    unittest.main()
