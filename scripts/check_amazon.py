#!/usr/bin/env python3
"""Refuses Amazon links that do not earn for the podcast's Associates account.

Usage:
  python3 scripts/check_amazon.py                        # all site sources
  python3 scripts/check_amazon.py content/post/315/index.md

A full Amazon link must carry ?tag=pointerpodc09-21. A short link hides its ID,
so only the ones listed in scripts/amazon_short_links.txt are accepted.
Messages are in Italian because the people publishing episodes read them.
"""
import glob
import html
import os
import re
import sys
from urllib.parse import parse_qs, urlsplit

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STORE_ID = "pointerpodc09-21"
SHORT_LIST = os.path.join(os.path.dirname(os.path.abspath(__file__)), "amazon_short_links.txt")
SHORT_HOSTS = {"amzn.to", "amzn.eu", "amzn.asia", "a.co", "link.amazon"}
# Any marketplace and its subdomains (www, music, ...).
STORE_RE = re.compile(r"(?:^|\.)amazon\.(?:com|it|de|fr|es|nl|se|pl|ie|ca|in|eg|sa|ae|sg"
                      r"|co\.uk|co\.jp|co\.za|com\.(?:au|be|br|mx|tr))$")
NOT_STORES = {"aws.amazon.com", "docs.aws.amazon.com", "developer.amazon.com"}
URL_RE = re.compile(r'''(?:(?:https?:)?//|(?<![\w./-])www\.)[^\s"'<>()\[\]{}`]+''', re.I)
TEXT_FILES = (".md", ".html", ".yaml", ".yml", ".toml", ".json", ".xml")


def known_short_links():
    with open(SHORT_LIST, encoding="utf-8") as f:
        return {line.strip() for line in f if line.strip() and not line.startswith("#")}


def problem(url, known):
    """Why this URL cannot be published, or None."""
    full = html.unescape(url)  # the feed escapes "&" twice
    full = full if "//" in full else "//" + full
    try:
        parts = urlsplit(full)
        host = (parts.hostname or "").rstrip(".")
    except ValueError:
        return None
    if host in SHORT_HOSTS:
        short = host + parts.path.rstrip("/")
        if short in known:
            return None
        return ("link breve Amazon sconosciuto, usa il link completo con ?tag=%s "
                "(o aggiungilo a scripts/amazon_short_links.txt se è nostro): %s" % (STORE_ID, url))
    if host in NOT_STORES or not STORE_RE.search(host):
        return None
    if parse_qs(parts.query).get("tag") == [STORE_ID]:
        return None
    return "link Amazon senza tag=%s: %s" % (STORE_ID, url)


def problems(text):
    known = known_short_links()
    found = []
    for match in URL_RE.finditer(html.unescape(text)):
        message = problem(match.group(0).rstrip(".,;:!?*_"), known)
        if message:
            found.append(message)
    return found


def default_paths(root=REPO_ROOT):
    paths = [os.path.join(root, name) for name in ("config.toml", "readme.md", "frontmatter.json")]
    for folder in ("archetypes", "content", "data", "i18n", "layouts"):
        paths += glob.glob(os.path.join(glob.escape(root), folder, "**", "*"), recursive=True)
    return sorted(p for p in paths if p.endswith(TEXT_FILES) and os.path.isfile(p))


def check_paths(paths):
    """Returns one "file: message" line for every bad link."""
    found = []
    for path in paths:
        with open(path, encoding="utf-8-sig", errors="replace") as f:
            found += ["%s: %s" % (path, message) for message in problems(f.read())]
    return found


def main(argv=None):
    paths = (sys.argv[1:] if argv is None else argv) or default_paths()
    found = check_paths(paths)
    for line in found:
        print("ERROR %s" % " ".join(line.split()))
    print("Checked %d files: %d Amazon link errors" % (len(paths), len(found)))
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
