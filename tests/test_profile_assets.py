"""Checks on the generated profile sections and the README that uses them."""
import json
import re
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"
SVGS = sorted(ASSETS.glob("*.svg"))
FORBIDDEN = ("<script", "<animate", "<set ", "<foreignObject", "@import", "url(http", "href=\"http", "src=\"http")


class ProfileAssetsTest(unittest.TestCase):
    def test_every_svg_parses_is_script_free_and_small(self):
        self.assertTrue(SVGS, "no SVGs found; run scripts/build_profile.py")
        for path in SVGS:
            text = path.read_text(encoding="utf-8")
            ET.fromstring(text)  # raises if it is not well-formed XML
            for token in FORBIDDEN:
                self.assertNotIn(token, text, f"{path.name} contains {token!r}")
            self.assertLess(path.stat().st_size, 2_500_000, path.name)

    def test_readme_images_and_links_exist(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        for target in re.findall(r"\]\((?!https?:)([^)#]+)\)", readme):
            self.assertTrue((ROOT / target).exists(), f"README points at missing file {target}")

    def test_stats_card_matches_saved_data(self):
        data = json.loads((ASSETS / "profile-data.json").read_text())
        stats = (ASSETS / "stats.svg").read_text(encoding="utf-8")
        for expected in (f'{data["commits"]:,}', str(data["repos_total"]), str(data["pull_requests"]), str(data["stars"])):
            self.assertIn(f">{expected}<", stats)
        # Only aggregates and public repositories are saved: no per-repository data besides public_repos.
        self.assertEqual(data["repos_public"], len(data["public_repos"]))
        allowed = {"generated", "user", "created", "followers", "pull_requests", "repos_total", "repos_public",
                   "stars", "commits", "first_day", "days", "languages", "public_repos", "public_only"}
        self.assertEqual(set(data), allowed)

    def test_typing_strip_has_one_tspan_per_letter(self):
        text = (ASSETS / "typing.svg").read_text(encoding="utf-8")
        first = re.search(r'<text y="54" class="mono ty-char ty-p0".*?</text>', text, re.S).group(0)
        self.assertEqual(first.count("<tspan"), len("retrievalaugmentedgeneration") + 1)  # letters + the hyphen


if __name__ == "__main__":
    unittest.main()
