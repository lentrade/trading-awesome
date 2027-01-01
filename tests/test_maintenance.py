import datetime as dt
import io
import json
import sys
import unittest
import urllib.error
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from common import CATALOG_FILE, README_FILE, Entry, today  # noqa: E402
from maintenance import links_report, publish_readme, stale_report  # noqa: E402
from netcheck import FetchResult, latest_pypi_upload  # noqa: E402


class PublishTest(unittest.TestCase):
    def test_publishes_only_changed_files_in_one_commit(self):
        cases = [
            ({README_FILE: "readme", CATALOG_FILE: "csv"}, {"README.md": "readme", "data/catalog.csv": "csv"}),
            ({CATALOG_FILE: "csv"}, {"data/catalog.csv": "csv"}),
            ({README_FILE: "readme"}, {"README.md": "readme"}),
            ({}, {}),
        ]
        for changes, files in cases:
            gh = Mock()
            with (self.subTest(files=list(files)), patch("maintenance.changed_outputs", return_value=changes),
                  redirect_stdout(io.StringIO())):
                self.assertEqual(publish_readme(gh, "main", "abc"), 0)
                if not changes:
                    gh.commit_files.assert_not_called()
                    continue
                gh.commit_files.assert_called_once()
                self.assertEqual(gh.commit_files.call_args.args[:3], ("main", "abc", files))
                self.assertEqual(gh.commit_files.call_args.kwargs, {"force": False, "create": False})


class LinksReportTest(unittest.TestCase):
    def test_browser_verified_statuses_are_unverifiable(self):
        cases = {
            "TrendSpider": ("https://trendspider.com/", 502),
            "Investopedia": ("https://www.investopedia.com/", 402),
            "Northstar": ("https://crypto.daan.gg/", 530),
            "Other site": ("https://example.com/", 502),
        }
        entries = [Entry(Path("example.yml"), {"name": name, "url": url})
                   for name, (url, _) in cases.items()]
        results = {url: FetchResult(url, status=status, final_url=url) for url, status in cases.values()}
        with patch("maintenance.fetch", side_effect=results.__getitem__):
            body, findings = links_report(entries)

        self.assertTrue(findings)
        broken, unverified = body.split("<details>")
        self.assertIn("| Northstar |", broken)
        self.assertIn("| Other site |", broken)
        for name in ("TrendSpider", "Investopedia"):
            url, status = cases[name]
            self.assertNotIn(name, broken)
            self.assertIn(f"- {name}: {url} (HTTP {status})", unverified)

    def test_other_statuses_and_domain_changes_still_count_as_findings(self):
        url = "https://trendspider.com/"
        entry = Entry(Path("trendspider.yml"), {"name": "TrendSpider", "url": url})
        with patch("maintenance.fetch", return_value=FetchResult(url, status=404, final_url=url)):
            body, findings = links_report([entry])
        self.assertTrue(findings)
        self.assertIn(f"| TrendSpider | site | {url} | HTTP 404 |", body)

        with patch("maintenance.fetch", return_value=FetchResult(url, status=502, final_url="https://example.com/")):
            body, findings = links_report([entry])
        self.assertTrue(findings)
        self.assertIn(f"| TrendSpider | {url} | https://example.com/ |", body)


class PyPIUploadTest(unittest.TestCase):
    def test_selects_latest_non_yanked_upload(self):
        body = {"files": [
            {"upload-time": "2025-01-03T00:00:00Z", "yanked": "withdrawn"},
            {"upload-time": "2025-01-01T00:00:00Z"},
            {"upload-time": "invalid"},
            {"upload-time": "2025-01-05Z"},
            {"upload-time": "2025-01-02T00:00:00Z", "yanked": False},
            {"upload-time": "2999-01-01T00:00:00Z"},
        ]}
        with patch("netcheck.urllib.request.urlopen", return_value=io.BytesIO(json.dumps(body).encode())) as open_url:
            latest = latest_pypi_upload("Example_Package")
        self.assertEqual(latest, dt.datetime(2025, 1, 2, tzinfo=dt.timezone.utc))
        request = open_url.call_args.args[0]
        self.assertEqual(request.full_url, "https://pypi.org/simple/example-package/")
        self.assertEqual(request.get_header("Accept"), "application/vnd.pypi.simple.v1+json")

    def test_unreachable_index_and_invalid_project_name(self):
        with patch("netcheck.urllib.request.urlopen", side_effect=urllib.error.URLError("unavailable")) as open_url:
            self.assertIsNone(latest_pypi_upload("../wrong/name"))
            open_url.assert_not_called()
            self.assertIsNone(latest_pypi_upload("example"))


class StaleReportTest(unittest.TestCase):
    def setUp(self):
        self.now = dt.datetime.now(dt.timezone.utc)
        self.repo = "https://github.com/example/project"
        self.entry = Entry(Path("example.yml"), {
            "name": "Example",
            "repo": self.repo,
            "last_verified": today(),
        })
        self.gh = Mock()
        self.gh.repo_info.return_value = {
            "html_url": self.repo,
            "pushed_at": (self.now - dt.timedelta(days=400)).isoformat(),
        }

    def test_recent_upload_offsets_an_old_push_but_not_an_old_verification(self):
        self.entry.data.update(pypi="example", last_verified=today() - dt.timedelta(days=181))
        with patch("maintenance.latest_pypi_upload", return_value=self.now - dt.timedelta(days=7)):
            body, findings = stale_report([self.entry], self.gh)
        self.assertTrue(findings)
        self.assertIn("Not verified", body)
        self.assertNotIn("no pushes", body)

    def test_still_reports_an_inactive_project_with_an_old_or_unavailable_upload(self):
        self.entry.data["pypi"] = "example"
        for latest in (self.now - dt.timedelta(days=400), None):
            with self.subTest(latest=latest), patch("maintenance.latest_pypi_upload", return_value=latest):
                body, findings = stale_report([self.entry], self.gh)
                self.assertTrue(findings)
                self.assertIn("no pushes", body)
                if latest is not None:
                    self.assertIn(f"last PyPI upload {latest.date().isoformat()}", body)

    def test_old_sdk_does_not_make_an_api_stale(self):
        self.entry.data["repo_role"] = "sdk"
        body, findings = stale_report([self.entry], self.gh)
        self.assertFalse(findings)
        self.assertNotIn("no pushes", body)
        self.gh.repo_info.assert_called_once_with("example/project")

    def test_recent_upload_preserves_archived_project_finding(self):
        self.entry.data["pypi"] = "example"
        self.gh.repo_info.return_value["archived"] = True
        with patch("maintenance.latest_pypi_upload", return_value=self.now - dt.timedelta(days=7)):
            body, findings = stale_report([self.entry], self.gh)
        self.assertTrue(findings)
        self.assertIn("repository is archived", body)
        self.assertNotIn("no pushes", body)

    def test_inactivity_exception_preserves_other_findings(self):
        policy = {"maintenance": {"repo_inactivity_exceptions": {self.repo: "Maintainer answered a user issue."}}}
        with patch("maintenance.load_policy", return_value=policy):
            body, findings = stale_report([self.entry], self.gh)
            self.assertFalse(findings)
            self.assertNotIn("no pushes", body)

            self.entry.data["last_verified"] = today() - dt.timedelta(days=181)
            self.gh.repo_info.return_value["archived"] = True
            body, findings = stale_report([self.entry], self.gh)
        self.assertTrue(findings)
        self.assertIn("Not verified", body)
        self.assertIn("repository is archived", body)
        self.assertNotIn("no pushes", body)

    def test_sdk_repository_problems_remain_visible(self):
        self.entry.data["repo_role"] = "sdk"
        self.gh.repo_info.return_value.update(archived=True, html_url="https://github.com/new/project")
        body, findings = stale_report([self.entry], self.gh)
        self.assertTrue(findings)
        self.assertIn("repository is archived", body)
        self.assertIn("repository moved to https://github.com/new/project", body)
        self.assertNotIn("no pushes", body)

        self.gh.repo_info.return_value = None
        body, findings = stale_report([self.entry], self.gh)
        self.assertTrue(findings)
        self.assertIn("repository not found", body)
