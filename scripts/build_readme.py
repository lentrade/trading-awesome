"""Render README.md and data/catalog.csv from data/entries/*.yml.

Generated regions are delimited by HTML comments, for example::

    <!-- BEGIN GENERATED:table:brokerage -->
    ...
    <!-- END GENERATED:table:brokerage -->

Everything outside those markers is edited by hand.

Usage:
    python scripts/build_readme.py           # update both outputs in place
    python scripts/build_readme.py --check   # exit 1 if either file is out of date
"""

from __future__ import annotations

import argparse
import csv
import io
import re
import sys
from collections import Counter
from datetime import date
from pathlib import Path

from common import CATALOG_FILE, README_FILE, ROOT, Category, Entry, as_date, load_categories, load_entries, sort_key
from policy import LINK_RE

TABLE_HEADER = (
    "| Service | What it does | Markets / scope | API & packages | Public pricing / tariff |\n"
    "| --- | --- | --- | --- | --- |"
)
RECENT_LIMIT = 10
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
EMPTY_PACKAGE = re.compile(r"(?:Py|Go|PHP)(?:/(?:Py|Go|PHP))*: —")
MARKER_RE = re.compile(
    r"(<!-- BEGIN GENERATED:(?P<key>[a-z0-9:-]+) -->)(?P<body>.*?)(<!-- END GENERATED:(?P=key) -->)",
    re.DOTALL,
)


def compact_api(api: str) -> str:
    parts = [part for part in api.split(" · ") if not EMPTY_PACKAGE.fullmatch(part)]
    return " · ".join(parts) or "—"


def render_row(data: dict) -> str:
    name = f"**[{data['name']}]({data['url']})**"
    description = data["description"]
    if data.get("status") == "deprecated":
        name = f"~~{name}~~"
        note = data.get("deprecation_note", "").strip()
        description = f"{description} **Deprecated:** {note}" if note else f"{description} **Deprecated.**"
    return f"| {name} | {description} | {data['scope']} | {compact_api(data['api'])} | {data['pricing']} |"


def render_table(entries: list[Entry]) -> str:
    rows = [render_row(e.data) for e in sorted(entries, key=lambda e: sort_key(e.name))]
    return "\n".join([TABLE_HEADER, *rows])


def active_entries(entries: list[Entry]) -> list[Entry]:
    return [e for e in entries if e.data.get("status") != "deprecated"]


def render_recent(active: list[Entry]) -> str:
    dated = [(day, e) for e in active if (day := as_date(e.data.get("added")))]
    dated.sort(key=lambda item: (item[0], sort_key(item[1].name)), reverse=True)
    days: dict[date, list[str]] = {}
    for day, entry in dated[:RECENT_LIMIT]:
        days.setdefault(day, []).append(f"[{entry.name}]({entry.data['url']})")
    return "\n\n".join(
        f"**{day.day} {MONTHS[day.month - 1]} {day.year}** · {' · '.join(links)}"
        for day, links in days.items()
    )


def render_contents(categories: list[Category], active: list[Entry]) -> str:
    counts = Counter(e.data["category"] for e in active)
    groups: dict[str, list[str]] = {}
    for category in categories:
        link = f"[{category.short_title or category.title}](#{category.anchor}) ({counts[category.id]})"
        groups.setdefault(category.group, []).append(link)
    return "\n\n".join(f"**{group}**<br>\n{' · '.join(links)}" for group, links in groups.items())


def render_heading(category: Category) -> str:
    # GitHub centers the permalink vertically. A leading break keeps the first
    # of two lines below the sticky README bar without changing the fragment.
    return f"## <br>{category.heading}"


def csv_text(value: str) -> str:
    """Keep Markdown link labels and prevent formula evaluation in spreadsheet readers."""
    text = LINK_RE.sub(r"\1", value).replace("**", "").replace("`", "").strip()
    return "'" + text if text.startswith(("=", "+", "-", "@")) else text


def render_catalog(entries: list[Entry], categories: list[Category]) -> str:
    headings = {c.id: c.heading for c in categories}
    out = io.StringIO(newline="")
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["name", "category", "description", "scope", "api", "pricing", "last_verified", "url"])
    for entry in sorted(active_entries(entries), key=lambda e: sort_key(e.name)):
        data = entry.data
        writer.writerow([
            csv_text(entry.name), headings[data["category"]], csv_text(data["description"]),
            csv_text(data["scope"]), csv_text(compact_api(data["api"])), csv_text(data["pricing"]),
            as_date(data["last_verified"]).isoformat(), data["url"],
        ])
    return out.getvalue()


def render(readme: str, entries: list[Entry], categories: list[Category]) -> str:
    by_id = {c.id: c for c in categories}
    by_category: dict[str, list[Entry]] = {c.id: [] for c in categories}
    for entry in entries:
        by_category.setdefault(entry.data.get("category"), []).append(entry)
    active = active_entries(entries)

    seen: set[str] = set()

    def replace(match: re.Match) -> str:
        key = match.group("key")
        seen.add(key)
        kind, _, arg = key.partition(":")
        if kind in {"heading", "table"}:
            if arg not in by_id:
                raise SystemExit(f"README marker refers to unknown category '{arg}'")
            body = render_heading(by_id[arg]) if kind == "heading" else render_table(by_category[arg])
        elif key == "count":
            return f"{match.group(1)}{len(active)}{match.group(4)}"
        elif key == "category-count":
            return f"{match.group(1)}{len(categories)}{match.group(4)}"
        elif key == "recent":
            body = render_recent(active)
        elif key == "contents":
            body = render_contents(categories, active)
        else:
            raise SystemExit(f"Unknown README marker '{key}'")
        return f"{match.group(1)}\n{body}\n{match.group(4)}"

    result = MARKER_RE.sub(replace, readme)
    missing = [c.id for c in categories if f"table:{c.id}" not in seen]
    if missing:
        raise SystemExit(f"README has no table markers for categories: {', '.join(missing)}")
    return result


def generated_regions(readme: str) -> dict[str, str]:
    return {m.group("key"): m.group("body") for m in MARKER_RE.finditer(readme)}


def changed_outputs() -> dict[Path, str]:
    """Use one snapshot of the YAML for local builds and the publishing bot."""
    entries, categories = load_entries(), load_categories()
    current = README_FILE.read_text(encoding="utf-8")
    updated = render(current, entries, categories)
    catalog = render_catalog(entries, categories)
    changes = {}
    if current != updated:
        changes[README_FILE] = updated
    if not CATALOG_FILE.exists() or CATALOG_FILE.read_text(encoding="utf-8") != catalog:
        changes[CATALOG_FILE] = catalog
    return changes


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="fail if README.md or data/catalog.csv is out of date")
    args = parser.parse_args()

    changes = changed_outputs()
    if not changes:
        print("README.md and data/catalog.csv are up to date.")
        return 0
    if args.check:
        files = ", ".join(path.relative_to(ROOT).as_posix() for path in changes)
        print(f"Out of date: {files}. Run python scripts/build_readme.py", file=sys.stderr)
        return 1
    for path, content in changes.items():
        path.write_text(content, encoding="utf-8", newline="\n")
        print(f"{path.relative_to(ROOT).as_posix()} regenerated.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
