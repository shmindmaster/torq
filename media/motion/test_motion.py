"""Offline checks for the explainer pages and the integration deep-dive."""
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
MOTION = ROOT / "media" / "motion"
DOCS = ROOT / "docs" / "integration"

EXPLAINERS = {
    "title-card.html": 12,
    "lower-third.html": 12,
    "end-card.html": 14,
    "system-map.html": 24,
    "sto-chain.html": 26,
    "harmonize-funnel.html": 24,
    "same-luw.html": 22,
    "idempotency.html": 24,
    "approval-policy.html": 22,
}

DOC_HEADINGS = (
    "## Purpose",
    "## Endpoint or BAPI",
    "## Request and response",
    "## Messages",
    "## Reversal",
    "## Posting period and authorization",
)


class MotionPackTests(unittest.TestCase):
    def test_each_explainer_is_self_contained_and_seekable(self):
        for name, duration in EXPLAINERS.items():
            html = (MOTION / name).read_text(encoding="utf-8")
            self.assertIn(f'content="{duration}"', html, name)
            self.assertGreaterEqual(duration, 10, name)
            self.assertLessEqual(duration, 30, name)
            self.assertIn('q.get("t")', html, name)
            self.assertIn("window.__seek", html, name)
            self.assertIn("Geist", html, name)
            self.assertNotIn('id="caption"', html, name)
            self.assertNotIn("data-cap", html, name)
            self.assertIn('v === "9x16"', html, name)
            self.assertIn('v !== "16x9"', html, name)
            self.assertIn("dataset.ready", html, name)
            self.assertNotIn("<link ", html.lower(), name)
            self.assertNotIn("<script src", html.lower(), name)
            self.assertNotIn("http://", html.lower().replace("https://", ""), name)

    def test_document_numbers_are_badged_and_monospace(self):
        for name in ("sto-chain.html", "end-card.html", "idempotency.html", "harmonize-funnel.html", "system-map.html"):
            html = (MOTION / name).read_text(encoding="utf-8")
            self.assertIn("sys sap", html, name)
            self.assertIn("ui-monospace", html, name)
            self.assertRegex(html, r'<code class="docno">[0-9]{4,}</code>')

    def test_fonts_ship_with_the_pack(self):
        for name in ("Geist-Variable.woff2", "GeistMono-Variable.woff2"):
            self.assertGreater((MOTION / "fonts" / name).stat().st_size, 20000, name)

    def test_chain_numbers_are_unchanged(self):
        end = (MOTION / "end-card.html").read_text(encoding="utf-8")
        for number in ("4500002221", "0080006776", "4900009208", "5000003063"):
            self.assertIn(number, end)
        chain = (MOTION / "sto-chain.html").read_text(encoding="utf-8")
        for token in ("1710/171B", "1720/172A", "SEAL-3300"):
            self.assertIn(token, chain)

    def test_lower_third_is_a_template(self):
        html = (MOTION / "lower-third.html").read_text(encoding="utf-8")
        self.assertIn('q0.get("name")', html)
        self.assertIn("Dana Whitfield", html)
        self.assertIn("Geismar Works", html)

    def test_integration_pages_cover_every_operation(self):
        readme = (DOCS / "README.md").read_text(encoding="utf-8")
        pages = sorted(p.name for p in DOCS.glob("*.md") if p.name != "README.md")
        self.assertGreaterEqual(len(pages), 12)
        for name in pages:
            text = (DOCS / name).read_text(encoding="utf-8")
            for heading in DOC_HEADINGS:
                self.assertIn(heading, text, name)
            self.assertIn(name, readme, name)
            self.assertNotRegex(text, r"password:\s*[A-Za-z0-9]{6,}")
            self.assertIn("********", text, name)

    def test_readme_points_at_the_pack(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("Explainer motion pack", readme)
        self.assertIn("media/motion/render.mjs", readme)
        self.assertIn("docs/integration/", readme)


if __name__ == "__main__":
    unittest.main()
