import csv
import io
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from build_readme import (  # noqa: E402
    RECENT_LIMIT, changed_outputs, compact_api, generated_regions, render, render_catalog, render_row,
)
from common import README_FILE, Category, Entry, github_anchor, load_categories, load_entries, slugify  # noqa: E402


class BuildTest(unittest.TestCase):
    # README.md is not required to be up to date on a branch: the bot regenerates it
    # after merge. Rendering must still be deterministic.
    def test_render_is_idempotent(self):
        current = README_FILE.read_text(encoding="utf-8")
        once = render(current, load_entries(), load_categories())
        self.assertEqual(render(once, load_entries(), load_categories()), once)

    def test_contents_and_anchor_are_outside_collapsible_sections(self):
        readme = README_FILE.read_text(encoding="utf-8")
        visible = re.sub(r"<details\b.*?</details>", "", readme, flags=re.DOTALL | re.IGNORECASE)
        self.assertIn("\n## Table of Contents\n", visible)
        self.assertIn("contents", generated_regions(visible))

    def test_category_headings_keep_mobile_clearance_and_original_anchors(self):
        categories = load_categories()
        readme = render(README_FILE.read_text(encoding="utf-8"), [], categories)
        regions = generated_regions(readme)
        for category in categories:
            with self.subTest(category=category.id):
                heading = regions[f"heading:{category.id}"].strip()
                self.assertEqual(heading, f"## <br>{category.heading}")
                self.assertEqual(regions["contents"].count(f"](#{category.anchor})"), 1)

    def test_tables_are_sorted(self):
        regions = generated_regions(README_FILE.read_text(encoding="utf-8"))
        for key, body in regions.items():
            if not key.startswith("table:"):
                continue
            names = [line.split("[", 1)[1].split("]", 1)[0] for line in body.strip().splitlines()[2:]]
            self.assertEqual(names, sorted(names, key=str.casefold), key)

    def test_deprecated_row(self):
        row = render_row({"name": "Old", "url": "https://old.example/", "description": "Did things.",
                          "scope": "Research / automation", "api": "—", "pricing": "—",
                          "status": "deprecated", "deprecation_note": "Shut down in 2026-09."})
        self.assertTrue(row.startswith("| ~~**[Old](https://old.example/)**~~ | Did things. **Deprecated:** Shut down"))

    def test_helpers(self):
        self.assertEqual(slugify("kdb+ / q (Kx)"), "kdb-q-kx")
        self.assertEqual(slugify("LONA™"), "lonatm")
        self.assertEqual(github_anchor("4. Crypto market intelligence & on-chain analytics"),
                         "4-crypto-market-intelligence--on-chain-analytics")


class CatalogTest(unittest.TestCase):
    def setUp(self):
        self.categories = [Category("feeds", 1, "Feeds, FX & equities", "Markets", "Feeds")]
        self.template = "\n".join(
            f"<!-- BEGIN GENERATED:{key} --><!-- END GENERATED:{key} -->"
            for key in ("count", "category-count", "contents", "recent", "table:feeds")
        )
        self.entries = [
            Entry(Path(name + ".yml"), {
                "name": name, "category": "feeds", "url": f"https://{name.lower()}.example/",
                "description": 'Streams "L2" quotes, trades and candles.', "scope": "FX",
                "api": "[Docs](https://example.com/) · Go/PHP: — · [MCP](https://example.com/mcp)",
                "pricing": "Free for **100** calls on `Lite`, then €5.", "added": "2026-01-03",
                "last_verified": "2026-01-04",
            }) for name in ("Zulu", "Old", "alpha")
        ]
        self.entries[1].data.update(status="deprecated", deprecation_note="Archived.")

    def test_counts_and_recent_exclude_deprecated_but_table_keeps_them(self):
        regions = generated_regions(render(self.template, self.entries, self.categories))
        self.assertEqual(regions["count"], "2")
        self.assertEqual(regions["category-count"], "1")
        self.assertIn("[Feeds](#1-feeds-fx--equities) (2)", regions["contents"])
        self.assertEqual(regions["recent"].strip(),
                         "**3 Jan 2026** · [Zulu](https://zulu.example/) · [alpha](https://alpha.example/)")
        self.assertIn("**Deprecated:** Archived.", regions["table:feeds"])
        self.assertNotIn("Go/PHP: —", regions["table:feeds"])

    def test_recent_limits_entries_before_grouping(self):
        entries = [Entry(Path("example.yml"), dict(self.entries[0].data, name=f"Tool {i}", added=f"2026-01-{i:02}"))
                   for i in range(1, RECENT_LIMIT + 2)]
        recent = generated_regions(render(self.template, entries, self.categories))["recent"]
        self.assertEqual(recent.count("[Tool "), RECENT_LIMIT)
        self.assertNotIn("[Tool 1]", recent)
        self.assertLess(recent.index("**3 Jan"), recent.index("**2 Jan"))

    def test_only_empty_packages_are_omitted(self):
        self.assertEqual(compact_api("Py: — · Go: — · PHP: —"), "—")
        self.assertEqual(compact_api("Docs · Py/Go/PHP: — · SDK — direct HTTP"), "Docs · SDK — direct HTTP")
        self.assertEqual(compact_api("Go/PHP: direct HTTP"), "Go/PHP: direct HTTP")

    def test_csv_is_sorted_plain_text_and_round_trips(self):
        catalog = render_catalog(self.entries, self.categories)
        self.assertEqual(catalog, render_catalog(self.entries[::-1], self.categories))
        self.assertNotIn("\r", catalog)
        rows = list(csv.DictReader(io.StringIO(catalog), strict=True))
        self.assertEqual([row["name"] for row in rows], ["alpha", "Zulu"])
        self.assertEqual(rows[0], {
            "name": "alpha", "category": "1. Feeds, FX & equities", "scope": "FX",
            "description": 'Streams "L2" quotes, trades and candles.', "api": "Docs · MCP",
            "pricing": "Free for 100 calls on Lite, then €5.", "last_verified": "2026-01-04",
            "url": "https://alpha.example/",
        })

    def test_csv_neutralizes_formula_prefixes_after_removing_markup(self):
        self.entries[0].data.update(name="@example", api="[=1+1](https://example.com/)",
                                    pricing=" **+123**", scope="-123")
        catalog = render_catalog(self.entries[:1], self.categories)
        row = next(csv.DictReader(io.StringIO(catalog)))
        self.assertEqual([row[k] for k in ("name", "api", "pricing", "scope")],
                         ["'@example", "'=1+1", "'+123", "'-123"])

    def test_missing_and_stale_csv_detected_even_if_readme_matches(self):
        with tempfile.TemporaryDirectory() as tmp:
            readme, catalog = Path(tmp) / "README.md", Path(tmp) / "catalog.csv"
            readme.write_text(self.template, encoding="utf-8")
            with (patch("build_readme.README_FILE", readme), patch("build_readme.CATALOG_FILE", catalog),
                  patch("build_readme.load_entries", return_value=self.entries),
                  patch("build_readme.load_categories", return_value=self.categories)):
                changes = changed_outputs()
                self.assertEqual(set(changes), {readme, catalog})
                readme.write_text(changes[readme], encoding="utf-8")
                self.assertEqual(changed_outputs(), {catalog: changes[catalog]})
                catalog.write_text(changes[catalog], encoding="utf-8")
                self.assertEqual(changed_outputs(), {})
                self.entries[0].data["last_verified"] = "2026-02-01"
                self.assertEqual(set(changed_outputs()), {catalog})


if __name__ == "__main__":
    unittest.main()
