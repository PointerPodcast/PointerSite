#!/usr/bin/env python3
"""Checks on a built Hugo site. Usage: python3 scripts/check_site.py <built-site-dir>"""
import glob
import json
import os
import re
import sys
import unicodedata
import xml.etree.ElementTree as ET
from urllib.parse import unquote

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MANIFEST = os.path.join(REPO_ROOT, "tests", "published-paths.txt")
ATTR_RE = re.compile(r'''\b(?:href|src)\s*=\s*(?:"([^"]*)"|'([^']*)')''', re.I)


def report(name, problems, summary=""):
    if problems:
        print("FAIL %s: %s" % (name, problems[0]))
        for p in problems[1:]:
            print("     " + p)
        return False
    print("PASS %s%s" % (name, (": " + summary) if summary else ""))
    return True


def c1(site):
    if not os.path.isdir(site):
        return ["site dir not found: %s" % site]
    if not os.path.isfile(os.path.join(site, "index.html")):
        return ["index.html missing in %s" % site]
    return []


def c2(site):
    path = os.path.join(site, "index.xml")
    if not os.path.isfile(path):
        return ["index.xml missing"]
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError as e:
        return ["index.xml does not parse: %s" % e]
    ch = root.find("channel")
    if ch is None:
        return ["no <channel> element"]
    probs = []
    for tag in ("title", "link", "description"):
        el = ch.find(tag)
        if el is None or not (el.text or "").strip():
            probs.append("channel missing %s" % tag)
    items = ch.findall("item")
    if not items:
        probs.append("channel has no items")
    for i, it in enumerate(items):
        label = (it.findtext("title") or "item #%d" % i).strip()
        for tag in ("title", "guid", "pubDate"):
            if it.find(tag) is None:
                probs.append("item '%s' missing %s" % (label, tag))
        enc = it.find("enclosure")
        if enc is None or not enc.get("url"):
            probs.append("item '%s' missing enclosure url" % label)
    return probs


def c3(site):
    if not os.path.isfile(MANIFEST):
        return ["manifest not found: %s" % MANIFEST]
    with open(MANIFEST, encoding="utf-8") as f:
        paths = [l.rstrip("\n") for l in f if l.strip()]
    missing = [p for p in paths if not os.path.isfile(os.path.join(site, p))]
    if not missing:
        return []
    return ["%d of %d manifest paths missing; first %d:" % (len(missing), len(paths), min(20, len(missing)))] + \
           ["  " + p for p in missing[:20]]


def exists_nfc_tolerant(path):
    if os.path.isfile(path):
        return True
    for form in ("NFC", "NFD"):
        if os.path.isfile(unicodedata.normalize(form, path)):
            return True
    return False


KNOWN_BROKEN = os.path.join(REPO_ROOT, "tests", "known-broken-links.txt")


def load_known_broken():
    """'page -> link' lines known to be broken on the live site today."""
    if not os.path.isfile(KNOWN_BROKEN):
        return set()
    with open(KNOWN_BROKEN, encoding="utf-8") as f:
        return {ln.strip() for ln in f if ln.strip() and not ln.lstrip().startswith("#")}


def c4(site):
    broken = []
    pages = 0
    known = load_known_broken()
    seen = set()
    for dp, _, files in os.walk(site):
        for fn in files:
            if not fn.endswith(".html"):
                continue
            pages += 1
            page = os.path.join(dp, fn)
            rel = os.path.relpath(page, site)
            try:
                with open(page, encoding="utf-8", errors="replace") as f:
                    text = f.read()
            except OSError as e:
                broken.append("%s: unreadable (%s)" % (rel, e))
                continue
            for m in ATTR_RE.finditer(text):
                val = (m.group(1) if m.group(1) is not None else m.group(2)).strip()
                if not val.startswith("/") or val.startswith("//"):
                    continue
                target = val.split("#", 1)[0].split("?", 1)[0]
                target = unquote(target)
                full = os.path.join(site, target.lstrip("/"))
                if target.endswith("/"):
                    full = os.path.join(full, "index.html")
                if not exists_nfc_tolerant(full) and not exists_nfc_tolerant(os.path.join(full, "index.html")):
                    entry = "%s -> %s" % (rel, val)
                    seen.add(entry)
                    if entry not in known:
                        broken.append(entry)
    stale = sorted(known - seen)
    if stale:
        print("NOTE C4: %d allowlisted links no longer broken; remove them from tests/known-broken-links.txt" % len(stale))
    if broken:
        return ["%d NEW broken internal links in %d pages (not in tests/known-broken-links.txt):" % (len(broken), pages)] + \
               ["  " + b for b in broken[:200]] + \
               (["  ... %d more" % (len(broken) - 200)] if len(broken) > 200 else [])
    return []


def c5(site):
    p = os.path.join(site, "CNAME")
    if not os.path.isfile(p):
        return ["CNAME file missing"]
    with open(p, encoding="utf-8") as f:
        content = f.read().strip()
    if content != "pointerpodcast.it":
        return ["CNAME content is %r, expected 'pointerpodcast.it'" % content]
    return []


def c6(site):
    """Episode transcripts: all published, well formed, and only loaded on demand."""
    sources = glob.glob(os.path.join(REPO_ROOT, "content", "post", "*", "transcript.json"))
    if not sources:
        return ["no content/post/*/transcript.json in the repository"]
    # Recursive: a title with a slash in it gives a nested episode URL.
    published = sorted(glob.glob(os.path.join(site, "p", "**", "transcript.json"), recursive=True))
    probs = []
    if len(published) != len(sources):
        probs.append("%d transcripts in content/ but %d published" % (len(sources), len(published)))
    listings = {}
    for name in ("index.xml", os.path.join("search", "index.json")):
        path = os.path.join(site, name)
        if os.path.isfile(path):
            with open(path, encoding="utf-8") as f:
                listings[name] = f.read()
    for path in published:
        rel = os.path.relpath(path, site)
        try:
            with open(path, encoding="utf-8") as f:
                lines = json.load(f)
            ok = bool(lines) and all(
                isinstance(t, (int, float)) and isinstance(text, str) and text and "SPEAKER_" not in text
                for t, text in lines)
            ok = ok and all(a[0] <= b[0] for a, b in zip(lines, lines[1:]))
        except (ValueError, TypeError):
            ok = False
        if not ok:
            probs.append("%s: not a [[start, text], ...] list in time order" % rel)
            continue
        longest = max((text for _, text in lines), key=len)
        if len(longest) >= 60:
            probs += ["%s: text also found in %s" % (rel, name)
                      for name, listing in listings.items() if longest in listing]
    return probs[:20]


def main():
    if len(sys.argv) != 2:
        print("usage: check_site.py <built-site-dir>")
        return 2
    site = sys.argv[1]
    results = []
    p1 = c1(site)
    results.append(report("C1 build output has index.html", p1))
    if p1:
        print("Site dir unusable, skipping remaining checks.")
        return 1
    results.append(report("C2 feed index.xml", c2(site)))
    results.append(report("C3 manifest paths exist", c3(site)))
    results.append(report("C4 internal links resolve", c4(site)))
    results.append(report("C5 CNAME is pointerpodcast.it", c5(site)))
    results.append(report("C6 episode transcripts", c6(site)))
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
