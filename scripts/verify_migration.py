#!/usr/bin/env python3
"""Proves that the episode migration removed only the standard blocks.

Compares every content/post/*/index.md in the working tree with the one at a git ref,
on its own rules (it shares no code with scripts/migrate_episodes.py). For each file:
  - the front matter is unchanged, apart from an added `product` or `youtube`;
  - every old line is still there, or is a line of a standard block listed below,
    or became a `product` entry (same name, link and text);
  - no line appeared, and the kept lines are in the old order;
  - every old link is still in the file, or is one of the standard ones.

Usage: python3 scripts/verify_migration.py [ref] (default: origin/master)
"""
import collections
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SPOTIFY = "https://open.spotify.com/show/3XmDzcZv4rCIx1VpWrbrkh"
APPLE = "https://podcasts.apple.com/it/podcast/pointerpodcast/id1465505870"
GROUP = "https://t.me/pointerpodcastgruppo"
CHANNEL = "https://t.me/PointerPodcast"
INSTAGRAM = "https://www.instagram.com/pointerpodcast/"
FACEBOOK = "https://www.facebook.com/pointerPodcast/"
TWITTER = "https://twitter.com/PointerPodcast"
TWITCH = "https://www.twitch.tv/pointerpodcast"
LINKEDIN = "https://www.linkedin.com/company/pointerpodcast/"
YOUTUBE = "https://www.youtube.com/@pointerpodcast"
MAIL = "mailto:info@pointerpodcast.it"
SUPPORT_PAGE = "https://pointerpodcast.it/supportaci/"

# The standard blocks, line by line, without list markers. Nothing else may disappear.
STANDARD_HEADINGS = {
    "## Note della puntata", "## Note Puntata", "# Note Puntata",
    "## Supporta il PointerPodcast", "# Supporta il PointerPodcast",
    "### Lascia una recensione su Spotify o Apple Podcast",
    "## Prodotto della settimana", "## Acquista il Prodotto della settimana",
    "## I nostri contatti:", "I nostri contatti:",
}
STANDARD = {
    "Telegram": [
        "[Unitevi al nostro gruppo Telegram per discutere della puntata](%s)" % GROUP,
        "**Unisciti al nostro gruppo Telegram per discutere della puntata**: [%s](%s)" % (GROUP, GROUP),
    ],
    "listen": ["Ascolta la puntata su [Apple Podcast](%s) o [Spotify](%s)." % (APPLE, SPOTIFY)],
    "support": [
        "[Lascia una recensione su Spotify](%s)" % SPOTIFY,
        "[Lascia una recensione su Apple Podcast](%s)" % APPLE,
        "[La nostra pagina supportaci](%s)" % SUPPORT_PAGE,
        "[Fai acquisti partedendo dalla nostra vetrina Amazon](https://amzn.to/3V9YYXo)",
        "[Iscriviti ad Audible dal nostro link per ricevere 1 mese di ascolto gratuito, 60 giorni se sei già "
        "utente Amazon Prime](https://amzn.to/4xWsNtI)",
        "[Iscriviti a Kindle Unlimited dal nostro link per ricevere 3 mesi di letture gratuite]"
        "(https://link.amazon/A09Rq9L26)",
        "[Iscriviti a amazon music dal nostro link per ricevere 4 mesi di uso gratuito]"
        "(https://link.amazon/A0iInEXMJ)",
        "Acquista il prodotto della settimana o parti da uno dei link qui sotto per fare acquisti su Amazon!",
    ],
    "contacts": ["[%s](%s)" % pair for pair in (
        ("Gruppo Telegram", GROUP), ("Canale Telegram", CHANNEL), ("Instagram", INSTAGRAM),
        ("Facebook", FACEBOOK), ("Twitter", TWITTER), ("Mail", MAIL), ("Twitch", TWITCH),
        ("LinkedIn", LINKEDIN), ("YouTube", YOUTUBE))],
}
STANDARD_URLS = {SPOTIFY, APPLE, GROUP, CHANNEL, INSTAGRAM, FACEBOOK, TWITTER, TWITCH, LINKEDIN, YOUTUBE, MAIL,
                 SUPPORT_PAGE, "https://amzn.to/3V9YYXo", "https://amzn.to/4xWsNtI",
                 "https://link.amazon/A09Rq9L26", "https://link.amazon/A0iInEXMJ"}
# Headings that stay, one level lower.
DEMOTED = {
    "## PointerPicks": "### PointerPicks",
    "## Promozioni": "### Promozioni",
    "## Questa puntata del PointerPodcast è stata resa possibile da:":
        "### Questa puntata del PointerPodcast è stata resa possibile da:",
}

# Episodes 298 to 305 also had the standard Audible line at the top of the notes; it goes too.
PASTED_IN_NOTES = ["[Iscriviti ad Audible dal nostro link per ricevere 1 mese di ascolto gratuito, 60 giorni se sei "
                   "già utente Amazon Prime](https://amzn.to/4xWsNtI)"]

# One-off files: the exact old block of lines that may go.
SPECIAL = {
    "pointer_evolve": [
        "<!-- wp:paragraph -->",
        "<p>Ascolta la puntata su <a href=\"%s\">Apple Podcast</a> o su <a href=\"%s\">Spotify</a>!</p>"
        % (APPLE, SPOTIFY),
        "<!-- /wp:paragraph -->",
        "<!-- wp:paragraph -->",
        "<p>I nostri contatti:</p>",
        "<!-- /wp:paragraph -->",
        "<!-- wp:list -->",
        "<ul><li><a href=\"%s\">Instagram</a></li><li><a href=\"%s\">Facebook</a></li><li><a href=\"%s\">Twitter</a>"
        "</li><li><a href=\"%s\">Twitch</a></li><li>Mail: info@pointerpodcast.it</li><li><a href=\"%s\">"
        "Canale Telegram</a></li></ul>" % (INSTAGRAM, FACEBOOK, TWITTER, TWITCH, CHANNEL),
        "<!-- /wp:list -->",
    ],
    "auguri_reti_unificate": [
        "<p><iframe src=\"https://www.youtube.com/embed/UoAD5OAWKcA\" allow=\"accelerometer; autoplay; "
        "clipboard-write; encrypted-media; gyroscope; picture-in-picture\" allowfullscreen=\"\" width=\"560\" "
        "height=\"315\" frameborder=\"0\"></iframe></p>",
    ],
}
# Blocks that move to the end of the notes: a sponsor section, and a sponsor line under "Promozioni".
SPONSOR_HEADING = "## Questa puntata del PointerPodcast è stata resa possibile da:"
SPONSOR_ITEM = "- [Registrati a Codemotion Talent]("

URL = re.compile(r"(?:https?://|mailto:)[^\s\"'<>()\[\]]+[^\s\"'<>()\[\].,!;:]")


def split(source):
    parts = re.match(r"\A---\n(.*?\n)---[ \t]*\n(.*)\Z", source, re.S)
    if not parts:
        raise ValueError("front matter not found")
    return parts[1], parts[2]


def added_front_matter(old, new):
    """The `product` entries and `youtube` link added to the front matter; nothing else may differ."""
    old_lines, new_lines = old.rstrip("\n").split("\n"), new.rstrip("\n").split("\n")
    if new_lines[:len(old_lines)] != old_lines:
        raise ValueError("existing front matter changed")
    products, youtube = [], None
    rest = new_lines[len(old_lines):]
    if rest[:1] == ["product:"]:
        for line in rest[1:]:
            field = re.match(r'^(  - |    )(name|url|note): (".*")$', line)
            if not field:
                raise ValueError("unexpected front matter line %r" % line)
            if field[1] == "  - ":
                products.append({})
            products[-1][field[2]] = json.loads(field[3])
    elif len(rest) == 1 and rest[0].startswith("youtube: "):
        youtube = rest[0].split(" ", 1)[1]
    elif rest:
        raise ValueError("unexpected front matter lines %r" % rest)
    return products, youtube


def bare(line):
    return re.sub(r"^[-*]\s+", "", line.strip())


def lines_of(body):
    return [line.strip() for line in body.split("\n") if line.strip()]


def same_product(line, product):
    found = re.match(r"^\[(.+?)\]\(([^()\s]+)\)\s*(.*)$", bare(line))
    return bool(found) and (found[1].strip(), found[2], found[3].strip()) == (
        product["name"], product["url"], product.get("note", ""))


def moved_lines(old_lines):
    """The lines of the old body that the migration moves to the end of the notes."""
    moved, heading = [], ""
    for line in old_lines:
        if line.startswith("#"):
            heading = line
        if heading == SPONSOR_HEADING:
            moved.append(DEMOTED.get(line, line))
        elif heading.endswith("Supporta il PointerPodcast") and line.startswith(SPONSOR_ITEM):
            moved.append(line)
    return moved


def check(folder, old, new):
    """(problems, counts of what was removed) for one episode file."""
    old_front, old_body = split(old)
    new_front, new_body = split(new)
    products, youtube = added_front_matter(old_front, new_front)
    old_lines, new_lines = lines_of(old_body), lines_of(new_body)
    removed, problems = collections.Counter(), []
    block = SPECIAL.get(folder)
    if block:
        start = next((i for i in range(len(old_lines)) if old_lines[i:i + len(block)] == block), None)
        if start is None:
            return ["one-off block not found"], removed
        old_lines = old_lines[:start] + old_lines[start + len(block):]
        removed["one-off"] += len(block)
    left = collections.Counter(new_lines)
    waiting = list(products)
    kept = []
    for line in old_lines:
        target = DEMOTED.get(line, line)
        kind = next((name for name, lines in STANDARD.items() if bare(line) in lines), None)
        product = next((p for p in waiting if same_product(line, p)), None)
        if line in STANDARD_HEADINGS:
            removed["heading"] += 1
        elif kind:
            removed[kind] += 1
        elif bare(line) in PASTED_IN_NOTES:
            removed["pasted in notes"] += 1
        elif product:
            waiting.remove(product)
            removed["product"] += 1
        elif left[target]:
            left[target] -= 1
            kept.append(target)
        else:
            problems.append("lost: %r" % line)
    moved = moved_lines(old_lines)
    added = 0
    if moved and moved[0].startswith(SPONSOR_ITEM) and "### Promozioni" not in kept and left["### Promozioni"]:
        left["### Promozioni"] -= 1  # the heading put above a moved sponsor line
        added = 1
    problems += ["appeared: %r" % line for line, count in left.items() if count]
    problems += ["product not in the old text: %r" % product for product in waiting]

    stay = list(new_lines)
    if added:
        stay.remove("### Promozioni")
    for line in moved:
        if line in stay:
            stay.remove(line)
    if not problems and stay != [line for line in kept if line not in moved]:
        problems.append("kept lines changed order")
    if not problems and moved:
        tail = [line for line in new_lines if not (added and line == "### Promozioni")][-len(moved):]
        if tail != moved:
            problems.append("moved block is not whole at the end of the notes")
    gone = set(URL.findall(old)) - set(URL.findall(new)) - STANDARD_URLS
    if youtube:
        gone.discard("https://www.youtube.com/embed/" + youtube[-11:])
        if "/embed/" + youtube[-11:] not in old_body:
            problems.append("youtube link not in the old text")
    problems += ["link lost: %s" % url for url in sorted(gone)]
    return problems, removed


def main():
    ref = sys.argv[1] if len(sys.argv) > 1 else "origin/master"

    def git(*args):
        return subprocess.run(["git", "-C", ROOT, "-c", "core.quotePath=false", *args],
                              capture_output=True, check=True).stdout.decode("utf-8")

    paths = [p for p in git("ls-tree", "-r", "--name-only", ref, "content/post").splitlines()
             if p.endswith("/index.md")]
    total, failures, changed = collections.Counter(), [], 0
    for path in paths:
        folder = path.split("/")[2]
        old = git("show", "%s:%s" % (ref, path))
        try:
            with open(os.path.join(ROOT, path), encoding="utf-8", newline="") as f:
                new = f.read()
            if new == old:
                continue
            changed += 1
            problems, removed = check(folder, old, new)
        except (OSError, ValueError) as e:
            problems, removed = [str(e) or "check failed"], {}
        total.update(removed)
        failures += ["%s: %s" % (folder, problem) for problem in problems]
    print("%d episode files at %s, %d changed" % (len(paths), ref, changed))
    print("removed lines: " + ", ".join("%s %d" % item for item in sorted(total.items())))
    for failure in failures:
        print("FAIL " + failure)
    print("FAIL: %d problems" % len(failures) if failures else
          "PASS: only standard blocks were removed or moved to `product`")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
