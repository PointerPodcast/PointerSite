#!/usr/bin/env python3
"""One-time migration of content/post to the shared episode layout.

Removes the copied listen, support, contact and Telegram blocks (they now come from
data/links.yaml), moves the product of the week to the `product` front matter and
keeps everything else as written. Stops on anything it does not recognise.

Usage: python3 scripts/migrate_episodes.py [--dry-run]
Check the result with scripts/verify_migration.py.
"""
import glob
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SPOTIFY = "https://open.spotify.com/show/3XmDzcZv4rCIx1VpWrbrkh"
APPLE = "https://podcasts.apple.com/it/podcast/pointerpodcast/id1465505870"
GROUP = "https://t.me/pointerpodcastgruppo"

# Lines that are removed wherever they are.
TELEGRAM_LINES = {
    "[Unitevi al nostro gruppo Telegram per discutere della puntata](%s)" % GROUP,
    "**Unisciti al nostro gruppo Telegram per discutere della puntata**: [%s](%s)" % (GROUP, GROUP),
}
LISTEN_LINES = {"Ascolta la puntata su [Apple Podcast](%s) o [Spotify](%s)." % (APPLE, SPOTIFY)}

AUDIBLE_LINE = ("[Iscriviti ad Audible dal nostro link per ricevere 1 mese di ascolto gratuito, 60 giorni se sei "
                "già utente Amazon Prime](https://amzn.to/4xWsNtI)")

# Lines that are removed from a support or product section.
SUPPORT_LINES = {
    "[Lascia una recensione su Spotify](%s)" % SPOTIFY,
    "[Lascia una recensione su Apple Podcast](%s)" % APPLE,
    "[La nostra pagina supportaci](https://pointerpodcast.it/supportaci/)",
    "[Fai acquisti partedendo dalla nostra vetrina Amazon](https://amzn.to/3V9YYXo)",
    AUDIBLE_LINE,
    "[Iscriviti a Kindle Unlimited dal nostro link per ricevere 3 mesi di letture gratuite]"
    "(https://link.amazon/A09Rq9L26)",
    "[Iscriviti a amazon music dal nostro link per ricevere 4 mesi di uso gratuito]"
    "(https://link.amazon/A0iInEXMJ)",
    "Acquista il prodotto della settimana o parti da uno dei link qui sotto per fare acquisti su Amazon!",
}

CONTACT_LINES = {"[%s](%s)" % pair for pair in (
    ("Gruppo Telegram", GROUP),
    ("Canale Telegram", "https://t.me/PointerPodcast"),
    ("Instagram", "https://www.instagram.com/pointerpodcast/"),
    ("Facebook", "https://www.facebook.com/pointerPodcast/"),
    ("Twitter", "https://twitter.com/PointerPodcast"),
    ("Mail", "mailto:info@pointerpodcast.it"),
    ("Twitch", "https://www.twitch.tv/pointerpodcast"),
    ("LinkedIn", "https://www.linkedin.com/company/pointerpodcast/"),
    ("YouTube", "https://www.youtube.com/@pointerpodcast"),
)}

# A sponsor, not a product: it stays in the notes, under "Promozioni".
SPONSOR_ITEMS = ("[Registrati a Codemotion Talent](",)

HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*$")
PRODUCT = re.compile(r"^\[(?P<name>.+?)\]\((?P<url>[^()\s]+)\)\s*(?P<note>.*)$")


class Unknown(Exception):
    pass


def bare(line):
    """A line without its list marker and outer spaces."""
    return re.sub(r"^[-*]\s+", "", line.strip())


def section_of(title):
    if title == "Supporta il PointerPodcast" or title == "Lascia una recensione su Spotify o Apple Podcast":
        return "support"
    if title in ("Prodotto della settimana", "Acquista il Prodotto della settimana"):
        return "product"
    if title == "I nostri contatti:":
        return "contacts"
    if title in ("Note della puntata", "Note Puntata"):
        return "notes"
    if title in ("PointerPicks", "Promozioni"):
        return "subsection"
    if title == "Questa puntata del PointerPodcast è stata resa possibile da:":
        return "sponsor"
    raise Unknown("heading %r" % title)


def split_body(body):
    """(notes, products) of an episode body written the old way."""
    notes, sponsor, promos, products = [], [], [], []
    section = "notes"
    for line in body.split("\n"):
        text = bare(line)
        heading = HEADING.match(line)
        if heading or line.strip() == "I nostri contatti:":
            title = heading.group(2) if heading else line.strip()
            section = section_of(title)
            if section == "subsection":
                notes += ["", "### " + title]
                section = "notes"
            elif section == "sponsor":
                sponsor += ["### " + title]
            continue
        if section == "contacts":
            if text and text not in CONTACT_LINES:
                raise Unknown("contact line %r" % line)
        elif text in TELEGRAM_LINES or text in LISTEN_LINES or text == AUDIBLE_LINE:
            continue  # episodes 298 to 305 also pasted the Audible line into the notes
        elif section in ("support", "product"):
            if not text or text in SUPPORT_LINES:
                continue
            if text.startswith(SPONSOR_ITEMS):
                promos.append(line.rstrip())
                continue
            item = PRODUCT.match(text)
            if not item:
                raise Unknown("%s line %r" % (section, line))
            product = {"name": item["name"].strip(), "url": item["url"]}
            if item["note"]:
                product["note"] = item["note"].strip()
            products.append(product)
        elif section == "sponsor":
            sponsor.append(line)
        else:
            notes.append(line)
    if promos:
        if "### Promozioni" not in notes:
            notes += ["", "### Promozioni", ""]
        notes += promos
    if sponsor:
        notes += [""] + sponsor
    text = re.sub(r"\n(?:[ \t]*\n){2,}", "\n\n", "\n".join(notes))
    return text.strip("\n").rstrip(), products


def evolve(body):
    """pointer_evolve: the same two blocks, written as WordPress HTML."""
    start = body.index("<!-- wp:paragraph -->\n<p>Ascolta la puntata su <a ")
    end = body.index("<!-- /wp:list -->", start) + len("<!-- /wp:list -->")
    return body[:start].rstrip() + body[end:], []


def auguri(body):
    """auguri_reti_unificate: the video moves to the `youtube` front matter."""
    video = re.search(r'<p><iframe src="https://www\.youtube\.com/embed/([\w-]{11})"[^>]*></iframe></p>\n', body)
    if not video:
        raise Unknown("video embed not found")
    return (body[:video.start()] + body[video.end():]).strip("\n"), \
        ["youtube: https://www.youtube.com/watch?v=" + video.group(1)]


def product_lines(products):
    lines = ["product:"] if products else []
    for product in products:
        for i, (key, value) in enumerate(product.items()):
            lines.append("%s%s: %s" % ("  - " if i == 0 else "    ", key, json.dumps(value, ensure_ascii=False)))
    return lines


def migrate(folder, source):
    """The new content of an index.md."""
    parts = re.match(r"\A---\n(.*?\n)---[ \t]*\n(.*)\Z", source, re.S)
    if not parts:
        raise Unknown("front matter not found")
    front, body = parts.group(1), parts.group(2)
    if folder == "christmas_2022":  # an article, with none of the blocks
        return source
    added = []
    if folder == "pointer_evolve":
        body, added = evolve(body)
        body = body.strip("\n")
    elif folder == "auguri_reti_unificate":
        body, added = auguri(body)
    else:
        body, products = split_body(body)
        added = product_lines(products)
    if added:
        front = front.rstrip("\n") + "\n" + "\n".join(added) + "\n"
    return "---\n%s---\n%s" % (front, "\n%s\n" % body if body else "")


def main():
    dry_run = "--dry-run" in sys.argv[1:]
    changed, failed = 0, []
    paths = sorted(glob.glob(os.path.join(ROOT, "content", "post", "*", "index.md")))
    for path in paths:
        folder = os.path.basename(os.path.dirname(path))
        with open(path, encoding="utf-8", newline="") as f:
            source = f.read()
        try:
            result = migrate(folder, source)
        except (Unknown, ValueError) as e:
            failed.append("%s: %s" % (folder, e))
            continue
        if result != source:
            changed += 1
            if not dry_run:
                with open(path, "w", encoding="utf-8", newline="") as f:
                    f.write(result)
    print("%d files, %d changed, %d not understood" % (len(paths), changed, len(failed)))
    for problem in failed:
        print("  " + problem)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
