#!/usr/bin/env python3
"""Write data/transcript_lastmod.json: when each episode's transcript was last committed.

Usage: python3 scripts/transcript_dates.py [REPOSITORY]

Run it before Hugo. Hugo reads git dates for pages only, not for the files next to
them, so layouts/sitemap.xml takes the transcript dates from this file. It needs the
full git history: in a shallow clone every file looks changed by the last commit.
"""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUTPUT = Path("data", "transcript_lastmod.json")


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), "-c", "core.quotePath=false", *args],
                          check=True, capture_output=True, encoding="utf-8").stdout


def transcript_dates(root):
    """{page folder under content/, as Hugo's .File.Dir: ISO 8601 commit date}"""
    if git(root, "rev-parse", "--is-shallow-repository").strip() == "true":
        raise RuntimeError("shallow clone: check out the full history (fetch-depth: 0)")
    log = git(root, "log", "--format=%x00%cI", "--name-only", "--",
              ":(glob)content/**/transcript.json")
    dates = {}
    # Newest commit first, so the first date seen for a file is its last change.
    for commit in log.split("\0")[1:]:
        date, *paths = commit.split("\n")
        for path in filter(None, paths):
            folder = Path(path).parent.relative_to("content").as_posix() + "/"
            dates.setdefault(folder, date)
    return dates


def main(argv):
    root = Path(argv[0]) if argv else ROOT
    try:
        dates = transcript_dates(root)
    except (RuntimeError, subprocess.CalledProcessError) as error:
        print("transcript_dates: %s" % (getattr(error, "stderr", None) or error), file=sys.stderr)
        return 1
    output = root / OUTPUT
    output.parent.mkdir(exist_ok=True)
    output.write_text(json.dumps(dates, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print("%s: %d transcripts" % (OUTPUT, len(dates)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
