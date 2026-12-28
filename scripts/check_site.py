#!/usr/bin/env python3
"""Checks on a built Hugo site. Usage: python3 scripts/check_site.py <built-site-dir>"""
import datetime
import glob
import html
import json
import os
import re
import sys
import unicodedata
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from urllib.parse import unquote, urlsplit

import check_links

import check_amazon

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
        length = enc.get("length", "") if enc is not None else ""
        if enc is not None and not (length.isdigit() and int(length) > 0):
            probs.append("item '%s' missing or zero enclosure length" % label)
    return probs


# Our own show on other platforms. A link to one episode of it (Apple's ?i=…) is fine.
OUR_SHOW = (
    r"(?:open\.spotify\.com/(?:[\w-]+/)*show/3XmDzcZv4rCIx1VpWrbrkh"
    r"|apple\.com/[^\s\"'<>?]*id1465505870(?![^\s\"'<>]*[?&;]i=)"
    r"|music\.amazon\.[a-z.]+/podcasts/1f42f647-0aca-4c67-95d8-ac7bd5a87fe2(?!/episodes))")
OUR_SHOW_RE = re.compile(OUR_SHOW, re.I)
# "Ascoltaci su <link>" or a link on the whole phrase, but not "Ascoltaci e lascia una recensione su <link>".
LISTEN_RE = re.compile(
    r"(?:ascolta|ci trov)(?:(?!recension)[^<.])*<a\b[^>]*" + OUR_SHOW +
    r"|" + OUR_SHOW + r"[^>]*>\s*(?:ascolta|ci trov)(?:(?!recension)[^<])*<", re.I)
VIDEO_RE = re.compile(
    r"<(?:video|embed|object)\b"
    r"|<iframe\b[^>]*(?:youtube|youtu\.be|vimeo|dailymotion|twitch)", re.I)


def feed_extras(site):
    """The feed has no video embeds and no links to listen to our show elsewhere.

    They are removed by layouts/partials/description/feed.html. Links to our show are
    fine where the text under the same heading, or the heading, asks for a review.
    """
    try:
        items = ET.parse(os.path.join(site, "index.xml")).getroot().findall("channel/item")
    except (OSError, ET.ParseError):
        return []  # C2 reports a missing or malformed feed
    probs = []
    for item in items:
        for section in re.split(r"(?=<h[1-6])", item.findtext("description") or ""):
            show = LISTEN_RE if re.search("recension", section, re.I) else OUR_SHOW_RE
            for what, pattern in (("video embed", VIDEO_RE), ("link to listen elsewhere", show)):
                found = pattern.search(section)
                if found:
                    probs.append("item '%s': %s in the feed: %s"
                                 % (item.findtext("title"), what, found.group(0)[:120]))
    return probs[:20]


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


class Links(HTMLParser):
    """Every href and src of a page."""

    def __init__(self, text):
        super().__init__()
        self.urls = []
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        self.urls += [value for name, value in attrs if name in ("href", "src") and value is not None]


def proper_links(site):
    """Every link has a proper web address, and full links to our own site lead to a built file."""
    probs = []
    for rel, page in full_pages(site):
        for url in Links(page).urls:
            if url.startswith("data:"):
                continue
            problem = check_links.url_problem(url)
            if not problem and urlsplit(url).hostname in check_links.OUR_HOSTS:
                target = os.path.join(site, unquote(urlsplit(url).path).lstrip("/"))
                if not (exists_nfc_tolerant(target) or exists_nfc_tolerant(os.path.join(target, "index.html"))):
                    problem = "pagina o file che non esiste"
            if problem:
                probs.append("%s: %s: %s" % (rel, problem, url))
    return sorted(probs)[:50]


def c5(site):
    p = os.path.join(site, "CNAME")
    if not os.path.isfile(p):
        return ["CNAME file missing"]
    with open(p, encoding="utf-8") as f:
        content = f.read().strip()
    if content != "pointerpodcast.it":
        return ["CNAME content is %r, expected 'pointerpodcast.it'" % content]
    return []


class RobotsMeta(HTMLParser):
    """Whether a page asks search engines not to index it."""
    noindex = False

    def handle_starttag(self, tag, attrs):
        attrs = {name: (value or "").lower() for name, value in attrs}
        if tag == "meta" and attrs.get("name") == "robots" and "noindex" in attrs.get("content", ""):
            self.noindex = True


def c16(site):
    """No sitemap URL is noindex; every episode and /archives/ are listed and indexable."""
    try:
        root = ET.parse(os.path.join(site, "sitemap.xml")).getroot()
    except (OSError, ET.ParseError) as e:
        return ["sitemap.xml missing or unreadable: %s" % e]

    def nfc(path):
        return unicodedata.normalize("NFC", path)

    listed = {nfc(unquote(re.sub(r"^\s*https?://[^/]+/", "", loc.text.strip())))
              for loc in root.iter("{http://www.sitemaps.org/schemas/sitemap/0.9}loc")}
    probs = []
    noindex = set()
    for path in sorted(listed):
        try:
            with open(os.path.join(site, path, "index.html"), encoding="utf-8", errors="replace") as f:
                page = RobotsMeta()
                page.feed(f.read())
        except OSError:
            probs.append("%s: in the sitemap but not built" % path)
            continue
        if page.noindex:
            noindex.add(path)
            probs.append("%s: in the sitemap but noindex" % path)

    episodes = {nfc(rel.replace(os.sep, "/")[:-len("index.html")]): text
                for rel, text in full_pages(site) if 'data-pp-scope="card"' in text}
    if len(episodes) < episode_count():
        probs.insert(0, "%d episodes in content/ but %d episode pages" % (episode_count(), len(episodes)))
    required = dict(episodes)
    try:
        with open(os.path.join(site, "archives", "index.html"), encoding="utf-8") as f:
            required["archives/"] = f.read()
    except OSError:
        probs.append("archives/: not built")
    for path, text in sorted(required.items()):
        page = RobotsMeta()
        page.feed(text)
        if page.noindex and path not in noindex:
            probs.append("%s: must be indexable but is noindex" % path)
        if path not in listed:
            probs.append("%s: not in the sitemap" % path)
    return probs[:20]


class Head(HTMLParser):
    """The <title> and the named <meta> tags of a page."""

    def __init__(self, text):
        super().__init__()
        self.title, self.meta, self.in_title = "", {}, False
        self.feed(text.split("<body", 1)[0])

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "title":
            self.in_title = True
        elif tag == "meta":
            self.meta[attrs.get("name") or attrs.get("property")] = (attrs.get("content") or "").strip()

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False

    def handle_data(self, data):
        if self.in_title:
            self.title += data


def meta_problems(site):
    """Every page has its own title and description, repeated in the og: and twitter: tags."""
    probs = []
    seen = {"title": {}, "description": {}}
    for rel, text in sorted(full_pages(site)):
        head = Head(text)
        for what, value in (("title", head.title.strip()), ("description", head.meta.get("description", ""))):
            if value:
                seen[what].setdefault(value, []).append(rel)
            else:
                probs.append("%s: empty %s" % (rel, what))
            probs += ["%s: %s:%s differs from the %s" % (rel, prefix, what, what)
                      for prefix in ("og", "twitter") if head.meta.get("%s:%s" % (prefix, what), "") != value]
    for what, values in seen.items():
        probs += ["same %s %r on %d pages: %s" % (what, value, len(pages), ", ".join(pages[:4]))
                  for value, pages in values.items() if len(pages) > 1]
    return probs[:40]


def front_matter(index_md):
    with open(index_md, encoding="utf-8") as f:
        parts = f.read().split("---")
    return parts[1] if len(parts) > 2 else ""


def is_published(front):
    """False for what Hugo leaves out of the build: drafts and future dates."""
    if re.search(r"^draft:[ \t]*true\b", front, re.M | re.I):
        return False
    date = re.search(r"""^date:[ \t]*["']?(\d{4}-\d{2}-\d{2})""", front, re.M)
    return not date or date.group(1) <= datetime.date.today().isoformat()


def listing_text(name, raw):
    """What a feed or search index says, without the JSON or HTML escaping."""
    if name.endswith(".json"):
        try:
            raw = "\n".join(str(value) for item in json.loads(raw) for value in item.values())
        except (ValueError, AttributeError, TypeError):
            pass  # search the raw file instead
    return html.unescape(html.unescape(raw))


def c6(site):
    """Episode transcripts: all published, well formed, and only loaded on demand."""
    sources = [p for p in glob.glob(os.path.join(REPO_ROOT, "content", "post", "*", "transcript.json"))
               if is_published(front_matter(os.path.join(os.path.dirname(p), "index.md")))]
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
                listings[name] = listing_text(name, f.read())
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


TEXT_BLOCK_RE = re.compile(r'<div class="pp-text" hidden>\s*(<div class="pp-text__body">.*?</div>)\s*</div>', re.S)
TEXT_BODY_RE = re.compile(r'<div class="pp-text__body">(.*?)</div>', re.S)


def c13(site):
    """Every episode with a transcript has all of its text in the HTML, hidden; no other page has any."""
    waiting = {os.path.relpath(os.path.dirname(p), site)
               for p in glob.glob(os.path.join(site, "p", "**", "transcript.json"), recursive=True)}
    if not waiting:
        return ["no published transcripts"]
    probs = []
    for rel, page in full_pages(site):
        folder = os.path.dirname(rel)
        blocks = TEXT_BLOCK_RE.findall(page)
        if os.path.basename(rel) != "index.html" or folder not in waiting:
            if blocks:
                probs.append("%s: transcript text on a page that is not its episode" % rel)
            continue
        waiting.remove(folder)
        body = TEXT_BODY_RE.search(blocks[0]) if len(blocks) == 1 else None
        if not body:
            probs.append("%s: expected the transcript text once" % rel)
            continue
        try:
            with open(os.path.join(site, folder, "transcript.json"), encoding="utf-8") as f:
                spoken = [text for _, text in json.load(f)]
            expected = " ".join(spoken).split()
        except (ValueError, TypeError):
            continue  # C6 reports a malformed transcript
        shown = re.sub(r"</?p>", " ", body.group(1))  # any other tag means unescaped text
        if "<" in shown or html.unescape(shown).split() != expected:
            probs.append("%s: the text in the page differs from transcript.json" % rel)
        longest = max(spoken, key=len, default="")
        if len(longest) >= 60 and any(longest in listing_text(rel, tag)
                                      for tag in re.findall(r"<meta\b[^>]*>", page)):
            probs.append("%s: transcript text in a meta tag" % rel)
    probs += ["%s: transcript without an episode page" % folder for folder in waiting]
    return sorted(probs)[:20]


def full_pages(site):
    """(relative path, html) of every page built from the layouts.

    Files copied as they are from static/ and redirect stubs (no <body>) are left out.
    """
    for path in glob.glob(os.path.join(site, "**", "*.html"), recursive=True):
        if os.path.isfile(os.path.join(REPO_ROOT, "static", os.path.relpath(path, site))):
            continue
        with open(path, encoding="utf-8", errors="replace") as f:
            html = f.read()
        if "<body" in html:
            yield os.path.relpath(path, site), html


def episode_count():
    """Published posts that have an mp3."""
    count = 0
    for path in glob.glob(os.path.join(REPO_ROOT, "content", "post", "*", "index.md")):
        front = front_matter(path)
        if is_published(front) and re.search(r"^podcast:[ \t]*\S", front, re.M):
            count += 1
    return count


def c7(site):
    """A player on each episode post, one for the featured episode on the home, none elsewhere;
    analytics on every page."""
    probs = []
    cards = 0
    for rel, html in full_pages(site):
        if rel == "index.html":
            found = html.count('data-pp-scope="card"')
            if found != 1 and episode_count():
                probs.append("%s: expected one player, for the featured episode, found %d" % (rel, found))
        elif 'data-pp-scope="card"' in html:
            cards += 1
            if html.count('data-pp-scope="card"') != 1 or not rel.startswith("p" + os.sep):
                probs.append("%s: player card outside a single episode post" % rel)
        if "js-player" in html or "/js/plyr.js" in html:
            probs.append("%s: old Plyr player still present" % rel)
        if html.count("<audio") != html.count('<audio id="pp-audio"'):
            probs.append("%s: extra <audio> element" % rel)
        if html.count('id="pp-audio"') != 1:
            probs.append("%s: expected one shared player" % rel)
        if html.count("plausible.js") != 1:
            probs.append("%s: expected the analytics script once" % rel)
        if html.count("cloud.umami.is/script.js") != 1:
            probs.append("%s: expected the Umami script once" % rel)
    if cards != episode_count():
        probs.insert(0, "%d posts have an mp3 but %d pages have a player" % (episode_count(), cards))
    return probs[:20]


def c8(site):
    """The transcript button is on the episodes that have a transcript, and on no other."""
    probs = []
    with_button = 0
    for rel, html in full_pages(site):
        if 'data-pp-scope="card"' not in html:
            continue
        # The episode the card plays: on the home it is not the folder of the page.
        card = CARD_TAG_RE.search(html)
        card = card.group(0) if card else ""
        page = re.search(r'data-url="([^"]*)"', card)
        folder = os.path.join(site, unquote(page.group(1)).strip("/")) if page \
            else os.path.dirname(os.path.join(site, rel))
        url = re.search(r'data-transcript="([^"]*)"', card)
        button = 'data-pp-action="drawer"' in html
        if os.path.isfile(os.path.join(folder, "transcript.json")):
            with_button += 1
            if not (button and url):
                probs.append("%s: transcript without a button" % rel)
            elif not os.path.isfile(os.path.join(site, unquote(url.group(1)).lstrip("/"))):
                probs.append("%s: data-transcript points to a missing file" % rel)
        elif button or url:
            probs.append("%s: transcript button but no transcript" % rel)
    if not with_button:
        probs.append("no episode has a transcript button")
    return probs[:20]


def c9(site):
    """Every page carries the mini player and can be swapped by the in-site navigation."""
    probs = []
    for rel, html in full_pages(site):
        missing = [name for name, pattern in (
            ("mini player", r'class="?pp-mini[\s">]'),
            ("transcript panel", r'id="?pp-panel[\s">]'),
            ("router script", r'<script[^>]+src="?[^"\s>]*/player/router\.js'),
            ("content column", r'<main[^>]+class="?main[\s">]'),
        ) if not re.search(pattern, html)]
        if len(re.findall(r'class="[^"]*\bmain-container\b', html)) != 1:
            missing.append("one .main-container")
        if missing:
            probs.append(f"{rel}: missing {', '.join(missing)}")
    return probs


INVALID_YOUTUBE_RE = re.compile(r'data-invalid-youtube="?([^">]*)')


def c10(site):
    """Episodes whose `youtube` front matter the embed template could not read."""
    problems = []
    for dp, _, files in os.walk(site):
        for fn in files:
            if not fn.endswith(".html"):
                continue
            page = os.path.join(dp, fn)
            with open(page, encoding="utf-8", errors="replace") as f:
                for m in INVALID_YOUTUBE_RE.finditer(f.read()):
                    problems.append("%s: not a YouTube video URL (watch?v=, youtu.be/ or /live/): %s"
                                    % (os.path.relpath(page, site), m.group(1)))
    return sorted(problems)


class H1Counter(HTMLParser):
    count = 0

    def handle_starttag(self, tag, attrs):
        self.count += tag == "h1"


def check_h1(site):
    """Every page built from the layouts has exactly one h1."""
    probs = []
    for rel, page in full_pages(site):
        counter = H1Counter()
        counter.feed(page)
        if counter.count != 1:
            probs.append("%s: %d h1 elements, expected 1" % (rel, counter.count))
    probs.sort()
    return probs[:20] + (["... %d more" % (len(probs) - 20)] if len(probs) > 20 else [])


LD_JSON_RE = re.compile(r'''<script[^>]*\btype=["']?application/ld\+json["']?[^>]*>(.*?)</script>''', re.S | re.I)


def ld_json_problem(rel, page, wanted):
    """None if every JSON-LD block of the page parses and one of them has the wanted @type."""
    try:
        blocks = [json.loads(block) for block in LD_JSON_RE.findall(page)]
    except ValueError as e:
        return "%s: JSON-LD does not parse: %s" % (rel, e)
    if not any(isinstance(block, dict) and block.get("@type") == wanted for block in blocks):
        return "%s: no %s JSON-LD" % (rel, wanted)


def c15(site):
    """Structured data: PodcastSeries on the home, PodcastEpisode on every episode page."""
    probs = []
    episodes = 0
    for rel, page in full_pages(site):
        if rel == "index.html":
            probs.append(ld_json_problem(rel, page, "PodcastSeries"))
        elif 'data-pp-scope="card"' in page:
            episodes += 1
            probs.append(ld_json_problem(rel, page, "PodcastEpisode"))
    if not episodes:
        probs.append("no episode page found")
    return sorted(p for p in probs if p)[:20]


# The parts that layouts/partials/article/components/content.html puts on an episode page, in order.
SECTIONS = (
    ("description heading", r'<h2 id="descrizione">', False),
    ("listen links", r'<div class="pp-listen">', True),
    ("notes heading", r'<h2 id="note-puntata">', False),
    ("support section", r'<h2 id="supporta-il-pointerpodcast">', True),
    ("contacts", r'<h2 id="i-nostri-contatti">', True),
)


def c17(site):
    """Episode pages and feed items have the standard parts once, and in order."""
    probs = []
    for rel, page in full_pages(site):
        # Only under p/: a player elsewhere does not make a page an episode page.
        if not rel.startswith("p" + os.sep) or 'data-pp-scope="card"' not in page:
            continue
        last = 0
        for name, pattern, required in SECTIONS:
            found = [m.start() for m in re.finditer(pattern, page)]
            if len(found) > 1 or (required and not found):
                probs.append("%s: %s %d times" % (rel, name, len(found)))
            elif found:
                if found[0] < last:
                    probs.append("%s: %s out of order" % (rel, name))
                last = found[0]
    try:
        items = ET.parse(os.path.join(site, "index.xml")).getroot().findall("channel/item")
    except (OSError, ET.ParseError):
        items = []  # C2 reports a missing or malformed feed
    for item in items:
        text = item.findtext("description") or ""
        for name, pattern, required in SECTIONS:
            if required and name != "listen links" and len(re.findall(pattern, text)) != 1:
                probs.append("item '%s': expected the %s once in the feed" % (item.findtext("title"), name))
        if "pp-listen" in text or "Ascoltaci anche su" in text:
            probs.append("item '%s': listen links in the feed" % item.findtext("title"))
    return sorted(probs)[:20]


HOME_PAGE_RE = re.compile(r"^(?:page[/\\]\d+[/\\])?index\.html$")
CARD_TAG_RE = re.compile(r'<div\b[^>]*\bdata-pp-scope="card"[^>]*>')


def attr(tag, name):
    found = re.search(r'\b%s="([^"]*)"' % name, tag)
    return html.unescape(found.group(1)) if found else ""


def c18(site):
    """Home list cards (every page of the list): each opens its post and, if that post is an
    episode, plays that episode in the shared player. They link nowhere else."""
    pages = dict(full_pages(site))
    probs = []
    players = 0
    for rel, page in sorted(pages.items()):
        if not HOME_PAGE_RE.match(rel):
            continue
        for card in re.findall(r"<article\b.*?</article>", page, re.S):
            if "pp-card--list" not in card:
                continue
            opens = [attr(tag, "href") for tag in re.findall(r"<a\b[^>]*>", card)
                     if "pp-card__open" in attr(tag, "class").split()]
            if len(opens) != 1:
                probs.append("%s: a card with %d buttons to open the post" % (rel, len(opens)))
                continue
            url = opens[0]
            where = "%s: card for %s" % (rel, url)
            if any(attr(tag, "href") != url for tag in re.findall(r"<a\b[^>]*>", card)):
                probs.append("%s links somewhere else" % where)
            target = pages.get(os.path.join(unquote(url).strip("/"), "index.html"), "")
            episode = CARD_TAG_RE.search(target)
            scope = re.search(r'<div\b[^>]*\bdata-pp-scope="list"[^>]*>', card)
            buttons = card.count('data-pp-action="toggle"')
            if not episode:
                if scope or buttons:
                    probs.append("%s: play button but no episode" % where)
                continue
            if not scope or buttons != 1:
                probs.append("%s: expected one play button, found %d" % (where, buttons))
                continue
            players += 1
            for name in ("data-url", "data-src", "data-title", "data-art", "data-duration", "data-transcript"):
                if attr(scope.group(0), name) != attr(episode.group(0), name):
                    probs.append("%s: %s differs from the episode page" % (where, name))
            duration = attr(scope.group(0), "data-duration")
            if duration and "Durata %s" % duration not in html.unescape(card):
                probs.append("%s: duration not shown" % where)
    if not players:
        probs.append("no home list card can play an episode")
    return probs[:20]


def amazon_links(site):
    """Every Amazon link of the pages and the feed carries the store ID (see check_amazon.py).

    Old page copies that Hugo takes unchanged from static/ are not checked.
    """
    pages = []
    for ext in ("html", "xml"):
        pages += glob.glob(os.path.join(glob.escape(site), "**", "*." + ext), recursive=True)
    copied = os.path.join(REPO_ROOT, "static")
    return check_amazon.check_paths(
        p for p in sorted(pages) if not os.path.isfile(os.path.join(copied, os.path.relpath(p, site))))[:20]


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
    results.append(report("C14 no website-only extras in the feed", feed_extras(site)))
    results.append(report("C3 manifest paths exist", c3(site)))
    results.append(report("C4 internal links resolve", c4(site)))
    results.append(report("C19 links have a proper address", proper_links(site)))
    results.append(report("C16 sitemap and noindex agree", c16(site)))
    results.append(report("C5 CNAME is pointerpodcast.it", c5(site)))
    results.append(report("C11 unique titles and descriptions", meta_problems(site)))
    results.append(report("C6 episode transcripts", c6(site)))
    results.append(report("C13 transcript text in the HTML", c13(site)))
    results.append(report("C7 episode player", c7(site)))
    results.append(report("C8 transcript button", c8(site)))
    results.append(report("C9 mini player and navigation", c9(site)))
    results.append(report("C10 episode YouTube links are valid", c10(site)))
    results.append(report("C12 one h1 on every page", check_h1(site)))
    results.append(report("C15 structured data", c15(site)))
    results.append(report("C17 episode page structure", c17(site)))
    results.append(report("C18 home list cards", c18(site)))
    results.append(report("C19 Amazon links carry the store ID", amazon_links(site)))
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
