"""Sitemap lastmod comes from git, and follows the episode's transcript file.

The builds are skipped when Hugo or the theme submodule is missing.
"""
import importlib.util
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "transcript_dates.py"
OLD = "2021-03-01T10:00:00+01:00"
PAGE_EDIT = "2022-04-02T11:00:00+02:00"
TRANSCRIPT_EDIT = "2023-05-03T12:00:00+02:00"


def load_script():
    spec = importlib.util.spec_from_file_location("transcript_dates", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def git(repo, *args, date=OLD):
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.com",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.com",
               GIT_AUTHOR_DATE=date, GIT_COMMITTER_DATE=date,
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, env=env)


def write(repo, path, text):
    target = repo / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def commit(repo, date, files):
    for path, text in files.items():
        write(repo, path, text)
    git(repo, "add", "-A", date=date)
    git(repo, "commit", "-m", "change", date=date)


def lastmods(sitemap):
    found = {}
    for url in re.findall(r"<url>(.*?)</url>", sitemap.read_text(encoding="utf-8"), re.S):
        loc = re.search(r"<loc>(.*?)</loc>", url).group(1)
        lastmod = re.search(r"<lastmod>(.*?)</lastmod>", url)
        found[loc] = lastmod and datetime.fromisoformat(lastmod.group(1))
    return found


class Repo(unittest.TestCase):
    """A small git repository with two episodes and a guest."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="site-lastmod-")
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q")
        episode = "---\ntitle: %s\ndate: 2020-01-01\n---\ntext\n"
        commit(self.repo, OLD, {
            "content/post/1/index.md": episode % "one",
            "content/post/1/transcript.json": "[]",
            "content/post/2/index.md": episode % "two",
            "content/post/2/transcript.json": "[]",
            "content/guests/someone.md": "---\ntitle: someone\ndescription: bio\n---\ntext\n",
        })


class TranscriptDatesTest(Repo):
    def dates(self):
        return {k: datetime.fromisoformat(v) for k, v in load_script().transcript_dates(self.repo).items()}

    def test_date_of_the_last_commit_of_each_transcript(self):
        commit(self.repo, TRANSCRIPT_EDIT, {"content/post/1/transcript.json": "[1]"})
        self.assertEqual(self.dates(), {"post/1/": datetime.fromisoformat(TRANSCRIPT_EDIT),
                                        "post/2/": datetime.fromisoformat(OLD)})

    def test_page_edits_and_uncommitted_transcripts_do_not_count(self):
        commit(self.repo, PAGE_EDIT, {"content/post/1/index.md": "---\ntitle: new\n---\n"})
        write(self.repo, "content/post/3/transcript.json", "[]")
        self.assertEqual(self.dates(), {"post/1/": datetime.fromisoformat(OLD),
                                        "post/2/": datetime.fromisoformat(OLD)})

    def test_shallow_clone_is_refused(self):
        commit(self.repo, PAGE_EDIT, {"content/post/1/transcript.json": "[1]"})
        shallow = self.tmp / "shallow"
        subprocess.run(["git", "clone", "-q", "--depth", "1", self.repo.as_uri(), str(shallow)],
                       check=True, capture_output=True)
        with self.assertRaisesRegex(RuntimeError, "fetch-depth: 0"):
            load_script().transcript_dates(shallow)


@unittest.skipUnless(shutil.which("hugo") and
                     (ROOT / "themes" / "hugo-theme-stack-podcast" / "layouts").is_dir(),
                     "hugo or the theme submodule is missing")
class SitemapTest(Repo):
    """The repository's sitemap template, on the small repository."""

    def build(self):
        write(self.repo, "hugo.toml", 'baseURL = "https://example.org/"\nenableGitInfo = true\n')
        for name in ("sitemap.xml", "partials/seo/noindex.html"):
            write(self.repo, "layouts/" + name, (ROOT / "layouts" / name).read_text(encoding="utf-8"))
        for name in ("page", "list", "home"):
            write(self.repo, "layouts/_default/%s.html" % name if name != "home"
                  else "layouts/index.html", "{{ .Title }}")
        subprocess.run(["python3", str(SCRIPT), str(self.repo)], check=True, capture_output=True)
        site = self.tmp / "site"
        subprocess.run(["hugo", "--source", str(self.repo), "--destination", str(site),
                        "--cacheDir", str(self.tmp / "cache")], check=True, capture_output=True)
        return {k.replace("https://example.org/", ""): v for k, v in lastmods(site / "sitemap.xml").items()}

    def test_changed_transcript_gives_the_episode_a_newer_lastmod(self):
        before = self.build()["post/1/"]
        commit(self.repo, TRANSCRIPT_EDIT, {"content/post/1/transcript.json": "[1]"})
        after = self.build()
        self.assertEqual(before, datetime.fromisoformat(OLD))
        self.assertEqual(after["post/1/"], datetime.fromisoformat(TRANSCRIPT_EDIT))
        self.assertEqual(after["post/2/"], datetime.fromisoformat(OLD))

    def test_page_edited_after_its_transcript_keeps_its_own_date(self):
        commit(self.repo, TRANSCRIPT_EDIT, {"content/post/1/index.md": "---\ntitle: new\ndate: 2020-01-01\n---\n"})
        self.assertEqual(self.build()["post/1/"], datetime.fromisoformat(TRANSCRIPT_EDIT))

    def test_page_without_a_date_takes_the_commit_date(self):
        self.assertEqual(self.build()["guests/someone/"], datetime.fromisoformat(OLD))


@unittest.skipUnless(shutil.which("hugo") and
                     (ROOT / "themes" / "hugo-theme-stack-podcast" / "layouts").is_dir(),
                     "hugo or the theme submodule is missing")
class RealSiteTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory(prefix="site-lastmod-")
        cls.addClassCleanup(tmp.cleanup)
        cls.site = Path(tmp.name, "site")
        subprocess.run(["hugo", "--source", str(ROOT), "--destination", str(cls.site),
                        "--cacheDir", tmp.name + "/cache"], check=True, capture_output=True)

    def test_every_sitemap_url_has_a_lastmod(self):
        found = lastmods(self.site / "sitemap.xml")
        self.assertTrue(found)
        self.assertEqual([url for url, lastmod in found.items() if not lastmod], [])

    def test_categories_keep_the_date_of_their_newest_episode(self):
        # A git date on a category's _index.md stops Hugo from deriving its date.
        html = (self.site / "categories" / "index.html").read_text(encoding="utf-8")
        self.assertIn("<time", html)
        self.assertNotIn("0001-01-01", html)


class WorkflowTest(unittest.TestCase):
    def test_every_workflow_that_builds_the_site_has_the_history_and_the_dates(self):
        building = []
        for path in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
            text = path.read_text(encoding="utf-8")
            build = re.search(r"^\s*(run:\s*)?hugo --", text, re.M)
            if build:
                building.append(path.name)
                with self.subTest(workflow=path.name):
                    self.assertRegex(text, r"(?m)^\s*fetch-depth: 0$")
                    self.assertIn("scripts/transcript_dates.py", text[:build.start()])
        self.assertEqual(building, ["ci.yml", "pages.yml", "preview.yml"])


if __name__ == "__main__":
    unittest.main()
