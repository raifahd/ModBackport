import unittest

from processor.version_ranges import includes_version


class VersionRangeTests(unittest.TestCase):
    def test_required_target_ranges(self):
        self.assertIs(includes_version("[1.20.1,1.21)", "1.17.1"), False)
        self.assertIs(includes_version("[47.4.0,)", "37.1.1"), False)
        self.assertIs(includes_version("[1.17.1,1.18)", "1.17.1"), True)
        self.assertIs(includes_version("[37,)", "37.1.1"), True)

    def test_numeric_endpoints_and_union(self):
        for declaration, target, expected in [
            ("[1.0.0]", "1", True),
            ("(1.0,2.0]", "1", False),
            ("(,2.0)", "2", False),
            ("(,2.0]", "2.0.0", True),
            ("(,1.0],[1.2,)", "1.2", True),
            ("(,1.0],[1.2,)", "1.1", False),
            ("[1.9,1.11)", "1.10", True),
            ("(,)", "1.17.1", True),
        ]:
            with self.subTest(declaration=declaration, target=target):
                self.assertIs(includes_version(declaration, target), expected)

    def test_ambiguous_or_unsupported_declarations(self):
        for declaration in (
            "", "*", "1.17.1", ">=1.17.1", "[1.17.1-rc1,)", "[2,1)", "(1,1]",
            "[1,]", "(,1],[1.2,),", "[1,2) garbage", "[1,2),[3-SNAPSHOT,4)",
        ):
            with self.subTest(declaration=declaration):
                self.assertIsNone(includes_version(declaration, "1.17.1"))
