import io
import os
import sys
import tempfile
import unittest
import urllib.error
from contextlib import redirect_stdout

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
import check_episodes as ce  # noqa: E402
import post_comment as pc  # noqa: E402

BODY = ce.MARKER + "\nrapporto\n"


def comment(ident, body, kind="Bot", login="github-actions[bot]"):
    return {"id": ident, "body": body, "user": {"type": kind, "login": login}}


class Upsert(unittest.TestCase):
    def run_upsert(self, pages, body=BODY):
        calls = []

        def api(method, path, data=None):
            calls.append((method, path, data))
            if method == "GET":
                return pages[int(path.rsplit("=", 1)[1]) - 1]
            return {}
        pc.upsert(api, "o/r", 7, body)
        return calls

    def test_creates_when_there_is_none(self):
        calls = self.run_upsert([[comment(1, "altro")]])
        self.assertEqual(calls[-1], ("POST", "/repos/o/r/issues/7/comments", {"body": BODY}))

    def test_updates_its_own_comment_on_a_later_page(self):
        first = [comment(i, "x") for i in range(100)]
        calls = self.run_upsert([first, [comment(500, BODY)]])
        self.assertEqual(calls[-1], ("PATCH", "/repos/o/r/issues/comments/500", {"body": BODY}))

    def test_nothing_to_check_does_not_start_a_new_comment(self):
        empty = ce.MARKER + "\n## Controllo episodi\n\n" + pc.NOTHING + "\n"
        calls = self.run_upsert([[comment(1, "altro")]], empty)
        self.assertEqual([c[0] for c in calls], ["GET"])

    def test_nothing_to_check_still_replaces_an_old_report(self):
        empty = ce.MARKER + "\n" + pc.NOTHING + "\n"
        calls = self.run_upsert([[comment(9, BODY)]], empty)
        self.assertEqual(calls[-1], ("PATCH", "/repos/o/r/issues/comments/9", {"body": empty}))

    def test_keeps_reports_with_different_markers_apart(self):
        calls = self.run_upsert([[comment(1, "<!-- other -->\nx")]])
        self.assertEqual(calls[-1][0], "POST")

    def test_leaves_comments_written_by_people_alone(self):
        calls = self.run_upsert([[comment(1, BODY, "User", "someone")]])
        self.assertEqual(calls[-1][0], "POST")


class Main(unittest.TestCase):
    def run_main(self, api, env=None):
        with tempfile.TemporaryDirectory() as tmp:
            report = os.path.join(tmp, "report.md")
            with open(report, "w", encoding="utf-8") as f:
                f.write(BODY)
            out = io.StringIO()
            env = {"GITHUB_REPOSITORY": "o/r", "PR_NUMBER": "7", "GITHUB_TOKEN": "t"} if env is None else env
            with redirect_stdout(out):
                code = pc.main([report], env, api)
            return code, out.getvalue()

    def test_read_only_token_does_not_fail_the_job(self):
        def api(method, path, data=None):
            if method == "GET":
                return []
            raise urllib.error.HTTPError(path, 403, "Forbidden", {}, None)
        code, out = self.run_main(api)
        self.assertEqual(code, 0)
        self.assertIn("403", out)

    def test_missing_environment_does_not_fail_the_job(self):
        self.assertEqual(self.run_main(None, {})[0], 0)


if __name__ == "__main__":
    unittest.main()
