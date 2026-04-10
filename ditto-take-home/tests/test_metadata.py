import unittest
from pathlib import Path

from poster.metadata import parse_metadata, user_display_name

ROOT = Path(__file__).resolve().parents[1]


class TestMetadata(unittest.TestCase):
    def test_parse_user_01(self) -> None:
        meta = parse_metadata(ROOT / "assets" / "users" / "user_01" / "metadata.md")
        self.assertEqual(meta.get("name"), "Maddie")
        self.assertIn("gender", meta)
        self.assertEqual(user_display_name(meta), "Maddie")


if __name__ == "__main__":
    unittest.main()
