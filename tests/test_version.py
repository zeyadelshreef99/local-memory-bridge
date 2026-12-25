"""The version is written in several files; a release must not ship with them disagreeing."""

import json
from pathlib import Path
import tomllib
import unittest

from local_memory_bridge import __version__

ROOT = Path(__file__).resolve().parents[1]


class VersionTests(unittest.TestCase):
    def setUp(self):
        self.expected = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf8"))["project"][
            "version"
        ]

    def test_package_reports_the_released_version(self):
        self.assertEqual(__version__, self.expected)

    def test_registry_metadata_matches(self):
        server = json.loads((ROOT / "server.json").read_text(encoding="utf8"))
        self.assertEqual(server["version"], self.expected)
        self.assertEqual([x["version"] for x in server["packages"]], [self.expected])

    def test_documented_version_matches(self):
        for name, text in (
            ("README.md", f"alpha/prerelease ({self.expected})"),
            ("llms-install.md", f"on PyPI, version {self.expected}"),
            ("CHANGELOG.md", f"## {self.expected}"),
        ):
            with self.subTest(file=name):
                self.assertIn(text, (ROOT / name).read_text(encoding="utf8"))


if __name__ == "__main__":
    unittest.main()
