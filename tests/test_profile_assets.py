"""Checks on the generated profile sections and the README that uses them."""
import json
import re
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"
SVGS = sorted(ASSETS.glob("*.svg"))
FORBIDDEN = ("<script", "<animate", "<set ", "<foreignObject", "@import", "url(http", "href=\"http", "src=\"http")

sys.path.insert(0, str(ROOT / "scripts"))

import build_profile  # noqa: E402
import grounded  # noqa: E402
import render_skyline as skyline  # noqa: E402


def readme() -> str:
    return (ROOT / "README.md").read_text(encoding="utf-8")


def svg(name: str) -> str:
    return (ASSETS / name).read_text(encoding="utf-8")


def data() -> dict:
    return json.loads((ASSETS / "profile-data.json").read_text())


class ProfileAssetsTest(unittest.TestCase):
    def test_every_svg_parses_is_script_free_and_small(self):
        self.assertTrue(SVGS, "no SVGs found; run scripts/build_profile.py")
        for path in SVGS:
            text = path.read_text(encoding="utf-8")
            ET.fromstring(text)  # raises if it is not well-formed XML
            for token in FORBIDDEN:
                self.assertNotIn(token, text, f"{path.name} contains {token!r}")
            self.assertLess(path.stat().st_size, 1_000_000, path.name)

    def test_readme_images_and_links_exist(self):
        text = readme()
        targets = re.findall(r"\]\((?!https?:)([^)#]+)\)", text)
        targets += re.findall(r'(?:src|srcset|href)="(?!https?:|#)([^"]+)"', text)
        self.assertTrue(targets)
        for target in targets:
            self.assertTrue((ROOT / target).exists(), f"README points at missing file {target}")

    def test_every_section_is_used_by_the_readme(self):
        text = readme()
        for path in SVGS:
            self.assertIn(f"assets/{path.name}", text, f"{path.name} is generated but never shown")

    def test_every_image_has_alt_text(self):
        for tag in re.findall(r"<img [^>]*>", readme()):
            alt = re.search(r'alt="([^"]*)"', tag)
            self.assertTrue(alt and len(alt.group(1)) > 10, f"missing alt text: {tag[:80]}")

    def test_every_svg_embeds_its_fonts(self):
        for path in SVGS:
            text = path.read_text(encoding="utf-8")
            if "<text" in text:
                self.assertIn("data:font/woff;base64,", text, f"{path.name} would fall back to system fonts")

    def test_saved_data_holds_aggregates_only(self):
        d = data()
        self.assertEqual(d["repos_public"], len(d["public_repos"]))
        allowed = {"generated", "user", "created", "followers", "pull_requests", "repos_total", "repos_public",
                   "stars", "commits", "first_day", "days", "languages", "public_repos", "public_only"}
        self.assertEqual(set(d), allowed)

    def test_numbers_on_screen_match_saved_data(self):
        d = data()
        metrics = svg("metrics.svg")
        for expected in (f'{d["commits"]:,}', str(d["repos_total"]), str(d["pull_requests"]), str(d["stars"])):
            self.assertIn(f">{expected}<", metrics)
        for name in ("hero.svg", "card.svg"):
            self.assertIn(f'>{d["commits"]:,}<', svg(name), name)

    def test_hero_has_neon_particles_and_lens_glints_but_no_colour_photo(self):
        hero = svg("hero.svg")
        self.assertNotIn("data:image/jpeg", hero, "the colour photo must not be embedded in the hero")
        self.assertGreater(hero.count('<circle cx="'), 1000, "the particle portrait is missing")
        meta = json.loads((ASSETS / "portrait.json").read_text())
        self.assertEqual(len(meta["lenses"]), 2)
        self.assertEqual(hero.count('<clipPath id="hr-lens'), 2)

    def test_radar_shows_every_item_once(self):
        radar = svg("radar.svg")
        self.assertEqual(radar.count('class="rd-blip"'), len(build_profile.RADAR))
        for ring in build_profile.RINGS:
            self.assertIn(f">{ring}<", radar)

    def test_project_cards_are_public_repos(self):
        public = {r["name"] for r in data()["public_repos"]}
        for repo, *_ in build_profile.FEATURED:
            self.assertIn(repo, public)

    def test_scene_subtitles_agree_with_the_consumer(self):
        outcome = skyline.handle_events(skyline.EVENT_STREAM)
        scene = svg("skyline.svg")
        self.assertEqual(scene.count(". Applied.<"), len(outcome.accepted))
        self.assertEqual(scene.count("so it&#x27;s skipped.<"), len(outcome.duplicates))
        final = len(skyline.lit_windows_at(outcome.accepted, float("inf")))
        self.assertIn(f">WINDOWS LIT {final}/{len(skyline.WINDOWS)}<", scene)

    def test_footer_keeps_the_promise(self):
        self.assertIn("No events were applied twice", svg("footer.svg"))


class GroundedAnswerTest(unittest.TestCase):
    def test_the_wrong_source_is_caught_and_fixed(self):
        _, verdicts = grounded.run(data())
        fixed = [v for v in verdicts if v.status == "corrected"]
        self.assertEqual(len(fixed), 1)
        self.assertEqual((fixed[0].claim.cited, fixed[0].final), (4, 2))
        self.assertTrue(all(v.status != "unsupported" for v in verdicts))

    def test_every_final_citation_is_a_retrieved_source(self):
        ranked, verdicts = grounded.run(data())
        retrieved = {s.id for s, _ in ranked}
        for v in verdicts:
            self.assertIn(v.final, retrieved)

    def test_an_unsupported_claim_is_flagged_not_cited(self):
        sources = grounded.corpus(data())
        verdict = grounded.verify([grounded.Claim("He won a Nobel Prize in physics.", 1)], sources)[0]
        self.assertEqual(verdict.status, "unsupported")
        self.assertIsNone(verdict.final)

    def test_the_card_shows_what_the_checker_found(self):
        card = svg("answer.svg")
        self.assertIn("1 wrong source caught and fixed", card)
        self.assertIn("wrong source → [2]", card)


if __name__ == "__main__":
    unittest.main()
