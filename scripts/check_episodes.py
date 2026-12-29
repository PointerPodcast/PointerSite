#!/usr/bin/env python3
"""Validates episode files before they are published.

Usage:
  python3 scripts/check_episodes.py content/post/315/index.md [...]
  python3 scripts/check_episodes.py --changed-since HEAD^1
  python3 scripts/check_episodes.py --all

Errors make the exit status 1; warnings do not. Messages are in Italian because
the people publishing episodes read them.
"""
import argparse
import datetime
import glob
import json
import os
import re
import subprocess
import sys
import urllib.parse
import urllib.request

import check_amazon
import check_links

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MISSING_DESCRIPTION = "campo obbligatorio mancante o vuoto: description"
REQUIRED = ("title", "description", "date", "categories", "episode",
            "podcast", "type", "artwork", "duration")
DURATION_RE = re.compile(r"\d{2}:[0-5]\d:[0-5]\d")
KEY_RE = re.compile(r"([A-Za-z_][\w-]*)\s*:(.*)")
GUEST_RE = re.compile(r'"([^"\n]*)"\s*:\s*"([^"\n]*)"')
MARKER = "<!-- episode-check -->"
NOTHING = "Nessun file di episodio da controllare."
QUOTED_THEN_COMMENT_RE = re.compile(r'''("(?:[^"\\]|\\.)*"|'(?:[^']|'')*')\s+#.*''')
MAX_REPORT = 60000  # GitHub rejects comments longer than 65536 characters
# The same forms layouts/partials/youtube/id.html can embed.
YOUTUBE_RE = re.compile(r"https?://(?:(?:(?:www|m)\.)?youtube\.com/(?:watch\?(?:[^#]*&)?v=|live/)|youtu\.be/)"
                        r"[A-Za-z0-9_-]{11}(?:[?&#/].*)?")
# "key: |" or "key: >": the value is the indented block below, blank lines included.
BLOCK_RE = re.compile(r"[|>][+-]?[1-9]?[+-]?")
# The texts of archetypes/episode.md and of the readme example.
PLACEHOLDERS = {"primo paragrafo", "secondo paragrafo", "terzo paragrafo",
                "descrizione", "descrizione della puntata", "todo"}
# What layouts/partials/episode/ adds to every page, from data/links.yaml and `product`:
# an episode file holds only its own notes.
STANDARD_HEADINGS = {"note puntata", "note della puntata", "supporta il pointerpodcast",
                     "prodotto della settimana", "acquista il prodotto della settimana",
                     "i nostri contatti", "lascia una recensione su spotify o apple podcast"}
STANDARD_LINE_RE = re.compile(r"^\W*Unisciti al nostro gruppo Telegram per discutere della puntata"
                              r"|\[Iscriviti ad Audible dal nostro link"
                              r"|dalla nostra vetrina Amazon\]", re.I)
PRODUCT_KEYS = ("name", "url", "note")
# One tag of a list: "quoted", 'quoted' or bare. Commas inside quotes belong to the name.
TAG_RE = re.compile(r'''"([^"]*)"|'([^']*)'|([^\s,\[\]"'][^,\[\]"']*)''')


def read(path):
    with open(path, encoding="utf-8-sig", errors="replace") as f:
        return f.read()


def strip_comment(value):
    """Drops a YAML comment after the value on a "key: value" line."""
    if value[:1] in ('"', "'"):
        quoted = QUOTED_THEN_COMMENT_RE.fullmatch(value)
        return quoted.group(1) if quoted else value
    return re.sub(r"(^|\s)#.*", "", value).strip()


def parse(text):
    """Returns (front matter fields, body), or (None, text) without front matter.

    Reads only the subset of YAML that episodes use: top level "key: value",
    with continuation lines or a "|" block indented below the key. Hugo validates the YAML.
    """
    match = re.match(r"---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|$)", text, re.S)
    if not match:
        return None, text
    fields, blocks, key, block = {}, {}, None, None
    for line in match.group(1).splitlines():
        if block is not None:
            if not line.strip() or line[0] in " \t":
                block.append(line.strip())  # "#" is text here, not a comment
                continue
            block = None
        found = KEY_RE.match(line)
        if found:
            key = found.group(1)
            fields[key] = strip_comment(found.group(2).strip())
            blocks.pop(key, None)
            if BLOCK_RE.fullmatch(fields[key]):
                block = blocks[key] = []
        elif key and line.strip() and not line.lstrip().startswith("#"):
            fields[key] = (fields[key] + "\n" + line.strip()).strip()
    for key, value in fields.items():
        if key in blocks:
            fields[key] = "\n".join(blocks[key]).strip()
        elif len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            fields[key] = value[1:-1].strip()
    return fields, text[match.end():]


def description_problem(text):
    """Why a non-empty description cannot be published, or None."""
    if not any(c.isalnum() for c in text):
        return "description senza testo: scrivi la descrizione della puntata"
    for line in text.split("\n"):
        if line.strip().rstrip(".\u2026 ").lower() in PLACEHOLDERS:
            return "description contiene ancora il testo di esempio: %s" % line.strip()
    return None


def without_code(body):
    body = re.sub(r"^[ \t]*(```|~~~).*?^[ \t]*\1[ \t]*$", "", body, flags=re.S | re.M)
    return re.sub(r"`[^`\n]*`", "", body)


def structure_problems(body):
    """Standard blocks copied into an episode file, which would show twice."""
    problems = []
    for line in without_code(body).splitlines():
        heading = re.match(r"[ \t]{0,3}#{1,6}[ \t]+(.*)", line)
        title = (heading.group(1) if heading else line).strip(" \t#*").rstrip(":").lower()
        standard = title in STANDARD_HEADINGS and (heading or line.strip().endswith(":"))
        if standard or STANDARD_LINE_RE.search(line):
            problems.append("blocco standard da togliere, la pagina lo aggiunge da sola: %s" % line.strip())
    return problems


def product_problems(value):
    """`product` is a list of name, url and an optional note, one "key: value" per line."""
    if value in ("", "[]"):
        return []
    items = []
    for line in value.split("\n"):
        starts = line.startswith("- ") or line == "-"
        text = line[1:].strip() if starts else line
        if starts or not items:
            items.append({})
        if not text:
            continue
        found = KEY_RE.match(text)
        if not found or found.group(1) not in PRODUCT_KEYS:
            return ["product non leggibile, per ogni prodotto servono le righe name, url "
                    "e (facoltativa) note: %s" % line]
        items[-1][found.group(1)] = strip_comment(found.group(2).strip()).strip("\"'")
    if all(item.get("name") and re.match(r"https?://", item.get("url", "")) for item in items):
        return []
    return ["product: ogni prodotto deve avere name e un url che inizia con http"]


def link_problems(body):
    body = without_code(body)
    problems = []
    for line in body.splitlines():
        for match in re.finditer(r"\]\[\s*https?:[^\]]*\]?", line):
            problems.append("link scritto con le quadre, usa [testo](url): %s" % match.group(0))
        for match in re.finditer(r"\]\(", line):
            depth, end = 1, match.end()
            while end < len(line) and depth:
                depth += {"(": 1, ")": -1}.get(line[end], 0)
                end += 1
            if depth:
                problems.append("link senza parentesi di chiusura: %s" % line[match.start():])
            elif line[match.end():end - 1].strip() in ("", "<>"):
                problems.append("link con destinazione vuota: %s" % line.strip())
            elif not is_image(line, match.start()):
                problems += address_problems(destination(line[match.end():end - 1]))
            else:
                url = destination(line[match.end():end - 1])
                if "://" in url:  # a relative path is a picture next to the episode
                    problems += address_problems(url)
        definition = re.match(r"[ \t]{0,3}\[[^\]^]+\]:[ \t]*(<[^>]*>|\S+)", line)
        for url in HREF_RE.findall(line) + ([destination(definition.group(1))] if definition else []):
            problems += address_problems(url)
    return problems


HREF_RE = re.compile(r"""<a\b[^>]*?\bhref\s*=\s*["']([^"']*)["']""", re.I)


def destination(inside):
    """The address in "(<url>)" or '(url "title")'."""
    inside = inside.strip()
    if inside.startswith("<") and ">" in inside:
        return inside[1:inside.index(">")]
    return re.sub(r"""\s+(?:"[^"]*"|'[^']*')$""", "", inside)


def is_image(line, end):
    """Whether the "]" at position end closes the text of a picture."""
    depth = 0
    for i in range(end, -1, -1):
        depth += {"]": 1, "[": -1}.get(line[i], 0)
        if not depth:
            return line[i - 1:i] == "!"
    return False


def address_problems(url):
    problem = check_links.url_problem(url)
    return ["%s: %s" % (problem, url)] if problem else []


def plain_name(name):
    return bool(name) and name == os.path.basename(name) and name not in (".", "..")


def guest_problems(value, root):
    errors, warnings = [], []
    pairs = GUEST_RE.findall(value)
    if not pairs and value not in ("", "[]"):
        errors.append('guests non leggibile, formato atteso: [{"nomecognome": "nome_cognome.jpg"}]')
    for slug, image in pairs:
        page_dir = os.path.join(root, "content", "page", "guests", slug)
        if not plain_name(slug) or not glob.glob(os.path.join(glob.escape(page_dir), "*.md")):
            errors.append("guests: manca la pagina dell'ospite in content/page/guests/%s/" % slug)
        elif not os.path.isfile(os.path.join(root, "data", "guests", slug + ".json")):
            warnings.append("guests: manca data/guests/%s.json (l'ospite non compare nell'elenco)" % slug)
        if not plain_name(image) or not os.path.isfile(os.path.join(root, "static", "guest_images", image)):
            errors.append("guests: manca l'immagine static/guest_images/%s" % image)
    return errors, warnings


def probe_audio(url, opener=urllib.request.urlopen):
    """Returns (problem or None, size in bytes or None)."""
    request = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "episode-check"})
    try:
        with opener(request, timeout=10) as response:
            length = response.headers.get("Content-Length")
    except (OSError, ValueError) as error:
        return str(error), None
    return None, int(length) if length and length.isdigit() else None


def audio_url(name, root):
    config = os.path.join(root, "config.toml")
    if not os.path.isfile(config):
        return None
    found = re.search(r'^\s*hosting\s*=\s*"([^"]+)"', read(config), re.M)
    return found.group(1) + urllib.parse.quote(name) if found else None


def topic_names(root):
    """The names in data/topics.json, or None when there is no such file."""
    path = os.path.join(root, "data", "topics.json")
    return [topic["name"] for topic in json.loads(read(path))] if os.path.isfile(path) else None


def tag_list(value):
    """The names in `tags`, written as ["One", "Two"] or one "- One" per line."""
    if value.startswith("["):
        return ["".join(found).strip() for found in TAG_RE.findall(value)]
    items = (strip_comment(line.lstrip("-").strip()) for line in value.split("\n"))
    return [item.strip("\"'") for item in items if item]


def topic_problems(fields, root):
    """Returns (errors, warnings) about `tags`, the topics of the episode."""
    known = topic_names(root)
    if known is None:
        return [], []
    tags = tag_list(next((v for k, v in fields.items() if k.lower() == "tags"), ""))
    errors = ["tags: argomento che non è in data/topics.json: %s" % tag for tag in tags if tag not in known]
    warnings = [] if tags else ["nessun argomento: spuntane almeno uno in \"Argomenti\" nel modulo della PR "
                                "o scrivi tags nel file (nomi in data/topics.json)"]
    return errors, warnings


def same_episode(path, root, number):
    """Other episode files with this number: they would share the short link /<number>/."""
    found = []
    for other in all_episodes(root):
        if os.path.abspath(other) != os.path.abspath(path):
            fields = parse(read(other))[0] or {}
            if re.fullmatch(r"\d+", fields.get("episode", "")) and int(fields["episode"]) == number:
                found.append(os.path.relpath(other, root).replace(os.sep, "/"))
    return found


def check_file(path, root=REPO_ROOT, probe=None):
    """Returns (errors, warnings) for one Markdown file under content/post."""
    if os.path.islink(path):
        return ["il file è un symlink"], []
    if not os.path.isfile(path):
        return ["file non trovato"], []
    fields, body = parse(read(path))
    if fields is None:
        return ["front matter mancante (blocco tra due righe ---)"], []

    amazon_errors = check_amazon.problems(without_code(read(path)))
    folder = os.path.basename(os.path.dirname(os.path.abspath(path)))
    numbered = folder.isdigit()
    if not numbered and fields.get("type") == "post" and not fields.get("podcast"):
        return link_problems(body) + amazon_errors, ["non è un episodio (type: post), controllati solo i link"]

    errors, warnings = [], []
    for name in REQUIRED:
        if not fields.get(name):
            if name == "episode" and not numbered:
                warnings.append("episode mancante (accettato per le puntate speciali)")
            else:
                errors.append("campo obbligatorio mancante o vuoto: %s" % name)

    youtube = fields.get("youtube")
    if youtube and not YOUTUBE_RE.fullmatch(youtube):
        errors.append("youtube non è il link di un video (watch?v=, youtu.be/ o /live/): %s" % youtube)
    if fields.get("description") and description_problem(fields["description"]):
        errors.append(description_problem(fields["description"]))

    if fields.get("title", "").endswith(":"):
        errors.append("title incompleto: manca il titolo dopo i due punti")

    episode = fields.get("episode")
    if episode:
        if not re.fullmatch(r"\d+", episode):
            errors.append("episode deve essere un numero intero, trovato: %s" % episode)
        else:
            if numbered and int(episode) != int(folder):
                warnings.append("episode è %s ma la cartella è %s" % (episode, folder))
            for other in same_episode(path, root, int(episode)):
                errors.append("episode %d è già usato da %s: il link breve /%d/ può portare a una sola puntata"
                              % (int(episode), other, int(episode)))

    if fields.get("type") not in (None, "", "episode"):
        errors.append("type deve essere episode, trovato: %s" % fields["type"])

    duration = fields.get("duration")
    if duration and not DURATION_RE.fullmatch(duration):
        errors.append("duration deve essere HH:MM:SS, trovato: %s" % duration)

    date = fields.get("date")
    if date:
        try:
            day = datetime.date.fromisoformat(date[:10])
        except ValueError:
            errors.append("date non valida, usa AAAA-MM-GG: %s" % date)
        else:
            if day > datetime.date.today():
                warnings.append("date è nel futuro: Hugo non pubblica la puntata al merge")
    if fields.get("draft", "").lower() == "true":
        warnings.append("draft: true, la puntata non viene pubblicata")

    artwork = fields.get("artwork")
    if artwork and not (plain_name(artwork)
                        and os.path.isfile(os.path.join(root, "static", "artworks", artwork))):
        errors.append("artwork non trovato: static/artworks/%s" % artwork)

    size = fields.get("podcast_bytes")
    valid_size = None
    if not size:
        errors.append("campo obbligatorio mancante o vuoto: podcast_bytes (dimensione del file audio in byte)")
    elif re.fullmatch(r"[1-9]\d*", size):
        valid_size = int(size)
    else:
        errors.append("podcast_bytes deve essere un intero positivo, trovato: %s" % size)

    url = audio_url(fields["podcast"], root) if probe and fields.get("podcast") else None
    if url:
        problem, remote_size = probe(url)
        if problem:
            warnings.append("audio non raggiungibile: %s (%s)" % (url, problem))
        elif valid_size and remote_size and valid_size != remote_size:
            warnings.append("podcast_bytes è %d ma il file online è di %d byte" % (valid_size, remote_size))

    topic_errors, topic_warnings = topic_problems(fields, root)
    errors += topic_errors
    warnings += topic_warnings

    guest_errors, guest_warnings = guest_problems(fields.get("guests", ""), root)
    errors += guest_errors + product_problems(fields.get("product", ""))
    errors += structure_problems(body) + link_problems(body) + amazon_errors
    return errors, warnings + guest_warnings


def all_episodes(root, folder=None):
    pattern = "*" if folder is None else glob.escape(folder)
    return sorted(glob.glob(os.path.join(glob.escape(root), "content", "post", pattern, "*.md")))


def changed_episodes(root, base):
    """Markdown files of every episode folder whose Markdown changed since the git revision base.

    Other files (transcript.json, pictures) are not checked, so changing them alone
    does not bring up the problems of an old episode.
    """
    out = subprocess.run(
        ["git", "-C", root, "diff", "--name-only", "-z", "--no-renames", base, "HEAD", "--", "content/post"],
        check=True, capture_output=True).stdout
    found = set()
    for name in out.split(b"\0"):
        parts = os.fsdecode(name).split("/")
        if not parts[-1].endswith(".md"):
            continue
        if len(parts) > 3:
            found.update(all_episodes(root, parts[2]))
        elif len(parts) == 3 and parts[2] != "_index.md":  # the list page is not an episode
            path = os.path.join(root, *parts)
            if os.path.lexists(path):
                found.add(path)
    return sorted(found)


def had_no_description(root, base, name):
    """True when this file was already published without a description at revision base."""
    old = subprocess.run(["git", "-C", root, "show", "%s:%s" % (base, name.replace(os.sep, "/"))],
                         capture_output=True)
    if old.returncode:
        return False
    fields, _ = parse(old.stdout.decode("utf-8", errors="replace"))
    return fields is not None and not fields.get("description")


def code(text):
    """Text from the pull request, shown as inline code: no mentions, links or HTML."""
    return "`%s`" % " ".join(text.replace("`", "'").split())[:300]


def markdown(results):
    errors = sum(len(r[1]) for r in results)
    warnings = sum(len(r[2]) for r in results)
    lines = [MARKER, "## Controllo episodi", ""]
    if not results:
        lines.append(NOTHING)
    else:
        lines.append("%s File controllati: %d, errori: %d, avvisi: %d." %
                     ("❌" if errors else "✅", len(results), errors, warnings))
    for name, file_errors, file_warnings in results:
        if file_errors or file_warnings:
            lines += ["", "### " + code(name)]
            lines += ["- ❌ " + code(m) for m in file_errors]
            lines += ["- ⚠️ " + code(m) for m in file_warnings]
    text = "\n".join(lines) + "\n"
    if len(text) > MAX_REPORT:
        text = text[:text.rfind("\n", 0, MAX_REPORT)] + "\n\nRapporto troncato: vedi il log del job.\n"
    return text


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("files", nargs="*")
    parser.add_argument("--all", action="store_true", help="check every file in content/post")
    parser.add_argument("--changed-since", metavar="REV", help="check the episodes changed since REV")
    parser.add_argument("--offline", action="store_true", help="do not contact the audio host")
    parser.add_argument("--report", help="write a Markdown report to this file")
    parser.add_argument("--root", default=REPO_ROOT)
    args = parser.parse_args(argv)

    files = list(args.files)
    if args.all:
        files += all_episodes(args.root)
    if args.changed_since:
        files += changed_episodes(args.root, args.changed_since)

    probe = None if args.offline else probe_audio
    results = []
    for path in files:
        name = os.path.relpath(path, args.root)
        errors, warnings = check_file(path, args.root, probe)
        # Old episodes without a description stay that way; new ones must have it.
        if args.changed_since and MISSING_DESCRIPTION in errors and \
                had_no_description(args.root, args.changed_since, name):
            errors.remove(MISSING_DESCRIPTION)
            warnings.append("description mancante (accettato: la puntata era già senza)")
        results.append((name, errors, warnings))
        # One line per message, never starting with "::", so text from a pull
        # request cannot issue GitHub Actions workflow commands.
        for level, messages in (("ERROR", errors), ("WARN ", warnings)):
            for message in messages:
                print("%s %s: %s" % (level, " ".join(name.split()), " ".join(message.split())))
    print("Checked %d files: %d errors, %d warnings" %
          (len(results), sum(len(r[1]) for r in results), sum(len(r[2]) for r in results)))
    if args.report:
        with open(args.report, "w", encoding="utf-8", errors="replace") as f:
            f.write(markdown(results))
    return 1 if any(r[1] for r in results) else 0


if __name__ == "__main__":
    sys.exit(main())
