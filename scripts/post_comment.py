#!/usr/bin/env python3
"""Posts or updates the episode check comment on a pull request.

Usage: GITHUB_TOKEN=... GITHUB_REPOSITORY=owner/name PR_NUMBER=1 \
       python3 scripts/post_comment.py report.md

Never fails the job: pull requests from forks only get a read-only token, and
the report is also written to the job summary.
"""
import json
import os
import sys
import urllib.request

from check_episodes import NOTHING


def github_api(token, base="https://api.github.com"):
    def call(method, path, data=None):
        request = urllib.request.Request(
            base + path, method=method,
            data=None if data is None else json.dumps(data).encode("utf-8"),
            headers={"Authorization": "Bearer " + token,
                     "Accept": "application/vnd.github+json",
                     "User-Agent": "episode-check"})
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.load(response)
    return call


def upsert(api, repo, number, body):
    marker = body.split("\n", 1)[0]  # which of our comments this replaces
    page = 1
    while True:
        comments = api("GET", "/repos/%s/issues/%d/comments?per_page=100&page=%d" % (repo, number, page))
        for item in comments:
            if item["user"]["login"] == "github-actions[bot]" and (item["body"] or "").startswith(marker):
                api("PATCH", "/repos/%s/issues/comments/%d" % (repo, item["id"]), {"body": body})
                return
        if len(comments) < 100:
            break
        page += 1
    if NOTHING in body:  # nothing to say on a pull request we never commented on
        return
    api("POST", "/repos/%s/issues/%d/comments" % (repo, number), {"body": body})


def main(argv=None, env=os.environ, api=None):
    argv = sys.argv[1:] if argv is None else argv
    try:
        with open(argv[0], encoding="utf-8") as f:
            body = f.read()
        api = api or github_api(env["GITHUB_TOKEN"])
        upsert(api, env["GITHUB_REPOSITORY"], int(env["PR_NUMBER"]), body)
    except (OSError, KeyError, ValueError, IndexError) as error:
        print("Comment not posted (%r). The report is in the job summary." % error)
    else:
        print("Comment posted.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
