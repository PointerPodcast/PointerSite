#!/usr/bin/env python3
"""Writes an episode file from the form in a pull request description.

Run by .github/workflows/episode-form.yml in a checkout of the pull request
branch. It reads the event from GITHUB_EVENT_PATH, writes
content/post/<folder>/index.md, moves the uploaded cover to static/artworks/,
commits, pushes and reports in a pull request comment (in Italian).

The description is untrusted text: it never reaches a shell, file names are
built only from validated values and front matter strings are quoted.
"""
import datetime
import hashlib
import json
import os
import re
import subprocess
import sys
import unicodedata
import urllib.parse

import check_episodes as ce
import post_comment as pc

FORM_MARKER = "<!-- episode-form -->"
REPORT_MARKER = "<!-- episode-form-report -->"
# Second line of a generated file: which pull request wrote it, and a digest of
# the rest, so that a file edited by hand is never overwritten.
STAMP_RE = re.compile(r"# episode-form pr=(\d+) sha256=([0-9a-f]{64})")
HEADINGS = {
    "numero episodio": "number", "titolo": "title", "descrizione": "description",
    "video youtube": "youtube",
    "data": "date", "durata": "duration", "copertina": "cover", "file audio": "podcast",
    "dimensione in byte": "podcast_bytes", "categorie": "categories",
    "argomenti": "topics", "ospiti": "guests",
    "cartella": "folder", "note puntata": "notes", "prodotto della settimana": "product",
    "checklist": "checklist",
}
# Show notes are free Markdown: only these headings end them.
ENDS = {"notes": ("product", "checklist"), "product": ("checklist",)}
IMAGE_RE = re.compile(r"\.(png|jpe?g|webp)\Z", re.I)
FOLDER_RE = re.compile(r"[a-z0-9][a-z0-9_-]{0,59}")
AUDIO_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,99}\.mp3")
GUEST_SLUG_RE = re.compile(r"[a-z0-9_-]+")
GUEST_IMAGE_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_. -]*\.(png|jpe?g|webp)", re.I)
# A line of the "Argomenti" list: "- [x] name".
TOPIC_RE = re.compile(r"(?:[-*+] ?)?\[ ?([xX]?) ?\] ?(.*)")
# "[name](url) optional note", with or without a list marker.
PRODUCT_RE = re.compile(r"(?:[-*+][ \t]+)?\[((?:[^\[\]]|\[[^\[\]]*\])+)\]"
                        r"\([ \t]*(https?://(?:[^\s()]|\([^\s()]*\))+)[ \t]*\)(.*)")
BOT = ["-c", "user.name=github-actions[bot]",
       "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com",
       "-c", "commit.gpgsign=false"]
APPROVE = ("Sui commit scritti dal bot gli altri controlli non partono da soli: nella pagina della PR "
           "premi **Approve workflows to run** per avviare CI, controllo episodi e anteprima.")


def parse_form(body):
    """Returns {field: text} for a description made from the template, else None."""
    if FORM_MARKER not in body:
        return None
    text = re.sub(r"<!--.*?-->", "", body.replace("\r\n", "\n").replace("\r", "\n"), flags=re.S)
    text = "".join(c for c in text if c in "\n\t" or (unicodedata.category(c) not in ("Cc", "Cs") and c not in "\ufffe\uffff"))
    form = {name: [] for name in HEADINGS.values()}
    current = None
    for line in text.split("\n"):
        heading = re.match(r"##[ \t]+(.+?)[ \t]*$", line)
        name = HEADINGS.get(heading.group(1).lower()) if heading else None
        if name and (current not in ENDS or name in ENDS[current]):
            current = name
        elif current:
            form[current].append(line)
    return {name: "\n".join(lines).strip() for name, lines in form.items()}


def is_filled(form):
    return any(form[name] for name in ("number", "folder", "title", "description", "date", "duration"))


def one_line(text):
    return " ".join(text.split())


def paragraphs(text):
    """One paragraph per non-empty line, separated by a blank line.

    Splitting on "\\n" alone and then on whitespace leaves no other line break (U+2028 is one
    for YAML), so nothing can get out of the indented block the text is written in.
    """
    return "\n\n".join(filter(None, (one_line(line) for line in text.split("\n"))))


def read_topics(text, root):
    """The ticked boxes of "Argomenti", in the order of data/topics.json. Returns (names, errors)."""
    known = ce.topic_names(root) or []
    ticked, errors = set(), []
    for line in filter(None, (one_line(l) for l in text.split("\n"))):
        found = TOPIC_RE.fullmatch(line)
        if not found:
            errors.append("Argomenti: riga non riconosciuta, spunta solo le caselle dell'elenco, "
                          "trovato: %s" % ce.code(line))
        elif found.group(1):
            if found.group(2) in known:
                ticked.add(found.group(2))
            else:
                errors.append("Argomenti: %s non è un argomento del sito, i nomi validi sono quelli "
                              "di data/topics.json" % ce.code(found.group(2)))
    return [name for name in known if name in ticked], errors


def read_fields(form, root, probe):
    """Validates everything but the cover. Returns (values, errors, notes)."""
    values, errors, notes = {}, [], []
    number = one_line(form["number"])
    folder = one_line(form["folder"])
    if number and not re.fullmatch(r"[0-9]{1,4}", number):
        errors.append("Numero episodio: scrivi solo il numero, trovato: %s" % ce.code(number))
        number = ""
    elif number:
        number = str(int(number))
    if folder and not FOLDER_RE.fullmatch(folder):
        errors.append("Cartella: solo lettere minuscole, numeri, _ e -, trovato: %s" % ce.code(folder))
    elif not folder and not number:
        errors.append("Numero episodio: campo obbligatorio")
    else:
        values["folder"] = folder or number
    values["number"] = number

    title = one_line(form["title"])
    if not title:
        errors.append("Titolo: campo obbligatorio")
    elif number and not title.lower().startswith("pointer["):
        title = "Pointer[%s]: %s" % (number, title)
    values["title"] = title
    values["description"] = paragraphs(form["description"])
    if not values["description"]:
        errors.append("Descrizione: campo obbligatorio")
    elif ce.description_problem(values["description"]):
        errors.append("Descrizione: scrivi la descrizione della puntata, trovato: %s" %
                      ce.code(values["description"]))

    values["youtube"] = one_line(form["youtube"])
    if values["youtube"] and not ce.YOUTUBE_RE.fullmatch(values["youtube"]):
        errors.append("Video YouTube: incolla il link di un video (watch?v=, youtu.be/ o /live/), "
                      "trovato: %s" % ce.code(values["youtube"]))

    date = one_line(form["date"])
    try:
        if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", date):
            raise ValueError
        datetime.date.fromisoformat(date)
    except ValueError:
        errors.append("Data: usa AAAA-MM-GG, trovato: %s" % ce.code(date))
    values["date"] = date

    values["duration"] = one_line(form["duration"])
    if not ce.DURATION_RE.fullmatch(values["duration"]):
        errors.append("Durata: usa HH:MM:SS, trovato: %s" % ce.code(values["duration"]))

    podcast = one_line(form["podcast"])
    if not podcast and "folder" in values:
        podcast = "pointer%s.mp3" % values["folder"]
    valid_podcast = bool(AUDIO_RE.fullmatch(podcast))
    if podcast and not valid_podcast:
        errors.append("File audio: scrivi solo il nome del file .mp3, senza spazi né indirizzo, "
                      "trovato: %s" % ce.code(podcast))
    values["podcast"] = podcast

    size = one_line(form["podcast_bytes"])
    if size and not re.fullmatch(r"[1-9][0-9]*", size):
        errors.append("Dimensione in byte: deve essere un numero intero, trovato: %s" % ce.code(size))
    elif not size and valid_podcast:
        url = ce.audio_url(podcast, root)
        problem, remote = probe(url) if url else ("indirizzo del server non configurato", None)
        if remote:
            size = str(remote)
            notes.append("Dimensione audio letta dal server: %s byte." % size)
        else:
            errors.append("Dimensione in byte: non riesco a leggerla da %s (%s). Carica il file mp3 "
                          "e poi modifica la descrizione, oppure scrivi la dimensione." %
                          (ce.code(url or podcast), ce.code(problem or "dimensione assente")))
    values["podcast_bytes"] = size

    categories = [one_line(c.strip().lstrip("-*")) for c in re.split(r"[,\n]", form["categories"])]
    values["categories"] = [c for c in categories if c] or ["Podcast"]

    values["topics"], problems = read_topics(form["topics"], root)
    errors += problems

    text = form["guests"]
    if text.startswith("["):
        pairs = ce.GUEST_RE.findall(text)
        unreadable = [] if pairs else [text]
    else:
        pairs, unreadable = [], []
        for line in filter(None, (l.strip().lstrip("-*").strip() for l in text.split("\n"))):
            slug, found, image = line.partition(":")
            if found:
                pairs.append((slug.strip(), image.strip()))
            else:
                unreadable.append(line)
    for slug, image in pairs:
        if not (GUEST_SLUG_RE.fullmatch(slug) and GUEST_IMAGE_RE.fullmatch(image)):
            unreadable.append("%s: %s" % (slug, image))
    for line in unreadable:
        errors.append("Ospiti: una riga per ospite, nomecognome: nome_cognome.jpg, trovato: %s" % ce.code(line))
    values["guests"] = pairs
    values["notes"] = form["notes"]
    values["product"] = []
    for line in filter(None, (one_line(l) for l in form["product"].split("\n"))):
        found = PRODUCT_RE.fullmatch(line)
        if not found or "](" in found.group(3):
            errors.append("Prodotto della settimana: un prodotto per riga, [nome](link), trovato: %s" %
                          ce.code(line))
            continue
        name, url, note = (part.strip() for part in found.groups())
        values["product"].append({"name": name, "url": url, "note": note})
    return values, errors, notes


def render(values, number):
    """The episode file, stamped for pull request `number`.

    The body holds the notes only: the layouts add the listen links, support and contacts.
    """
    quote = lambda value: json.dumps(value, ensure_ascii=False)  # a JSON string is valid YAML
    description = values["description"].split("\n")
    if len(description) == 1:
        description = ["description: " + quote(description[0])]
    else:  # a block, so that paragraphs can be read and edited
        description = ["description: |"] + ["  " + line if line else "" for line in description]
    lines = ["title: " + quote(values["title"])] + description + [
             "date: " + values["date"],
             "categories:"] + ["    - " + quote(c) for c in values["categories"]]
    if values["number"]:
        lines.append("episode: " + values["number"])
    lines += ["podcast: " + values["podcast"],
              "podcast_bytes: " + values["podcast_bytes"],
              "type: episode",
              "artwork: " + quote(values["artwork"]),
              "rss_artwork: true",
              "duration: " + values["duration"]]
    if values.get("youtube"):
        lines.append("youtube: " + quote(values["youtube"]))
    if values.get("topics"):
        lines.append("tags: " + json.dumps(values["topics"], ensure_ascii=False))
    if values["guests"]:
        lines.append("guests: [%s]" % ", ".join("{%s: %s}" % (quote(s), quote(i)) for s, i in values["guests"]))

    if values["product"]:
        lines.append("product:")
        for product in values["product"]:
            entry = ["%s: %s" % (key, quote(value)) for key, value in product.items() if value]
            lines += ["  - " + entry[0]] + ["    " + line for line in entry[1:]]

    body = "\n%s\n" % values["notes"] if values["notes"] else ""
    text = "---\n%s\n---\n%s" % ("\n".join(lines), body)
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return text.replace("---\n", "---\n# episode-form pr=%d sha256=%s\n" % (number, digest), 1)


def stamp(path):
    """Returns (pull request that generated the file or None, unchanged since)."""
    lines = ce.read(path).split("\n")
    found = STAMP_RE.fullmatch(lines[1]) if len(lines) > 2 else None
    if not found:
        return None, False
    rest = "\n".join(lines[:1] + lines[2:])
    return int(found.group(1)), hashlib.sha256(rest.encode("utf-8")).hexdigest() == found.group(2)


def git(root, *args, check=True):
    return subprocess.run(["git", "-C", root] + list(args), check=check, capture_output=True)


def inside(root, rel):
    """False when a symlink would take the path somewhere else."""
    return os.path.realpath(os.path.join(root, rel)) == os.path.join(os.path.realpath(root), rel)


def write_episode(root, form, number, base, probe):
    """Writes and stages the episode. Returns (path or None, errors, notes).

    Nothing is touched when there are errors.
    """
    values, errors, notes = read_fields(form, root, probe)
    if "folder" not in values:
        return None, errors, notes
    base_ref = "refs/remotes/origin/" + base
    merge_base = git(root, "merge-base", base_ref, "HEAD").stdout.decode().strip()
    out = git(root, "diff", "--name-status", "-z", "--no-renames", merge_base, "HEAD").stdout
    items = [os.fsdecode(item) for item in out.split(b"\0")]
    added = {path for status, path in zip(items[::2], items[1::2]) if status == "A"}

    def in_base(path):
        return any(git(root, "ls-tree", "--name-only", rev, "--", path).stdout
                   for rev in (merge_base, base_ref))

    folder = "content/post/" + values["folder"]
    target = folder + "/index.md"
    if in_base(folder):
        errors.append("La cartella %s esiste già sul sito: controlla il numero. Non sovrascrivo "
                      "le puntate già pubblicate." % ce.code(folder))
    elif not inside(root, target):
        errors.append("%s passa da un link simbolico, non lo scrivo." % ce.code(target))
    elif os.path.lexists(os.path.join(root, target)):
        author, untouched = stamp(os.path.join(root, target))
        if author != number or not untouched:
            errors.append("%s è stato scritto o modificato a mano: non lo sovrascrivo. Per rigenerarlo "
                          "dalla descrizione, cancella il file." % ce.code(target))

    # Files this pull request generated earlier, here or under another number.
    stale, placed = [], set()
    for path in sorted(added):
        if not re.fullmatch(r"content/post/[^/]+/index\.md", path) or os.path.islink(os.path.join(root, path)):
            continue
        author, untouched = stamp(os.path.join(root, path))
        if author != number:
            continue
        previous = ce.parse(ce.read(os.path.join(root, path)))[0] or {}
        placed.add("static/artworks/" + previous.get("artwork", ""))
        if path == target:
            continue
        if untouched:
            stale.append(path)
        else:
            notes.append("Il vecchio file %s è stato modificato a mano: se non serve più, cancellalo." %
                         ce.code(path))

    images = sorted(p for p in added if IMAGE_RE.search(p) and os.path.dirname(p) in ("", "static/artworks")
                    and os.path.isfile(os.path.join(root, p)) and not os.path.islink(os.path.join(root, p)))
    def moved_from(name):
        """Where an upload called `name` is now, if an earlier run renamed it."""
        for path in (name, "static/artworks/" + name):
            rev = git(root, "--literal-pathspecs", "log", "-1", "--format=%H", "--diff-filter=A",
                      merge_base + "..HEAD", "--", path).stdout.decode().strip()
            if rev:
                blob = git(root, "rev-parse", "%s:%s" % (rev, path)).stdout
                return [p for p in images if git(root, "rev-parse", "HEAD:" + p).stdout == blob]
        return []

    wanted = one_line(form["cover"])
    source = destination = None
    if wanted:
        matches = [p for p in images if os.path.basename(p) == wanted]
        if not matches and ce.plain_name(wanted):
            matches = moved_from(wanted)
        if matches:
            source = matches[0]
        elif ce.plain_name(wanted) and in_base("static/artworks/" + wanted):
            values["artwork"] = wanted
        else:
            errors.append("Copertina: non trovo %s tra le immagini caricate né in static/artworks/." %
                          ce.code(wanted))
    else:
        new = [p for p in images if p not in placed]
        pool = [p for p in new if "/" not in p] or new or images
        if len(pool) == 1:
            source = pool[0]
        elif pool:
            errors.append("Copertina: ci sono più immagini (%s), scrivi il nome di quella giusta." %
                          ", ".join(ce.code(os.path.basename(p)) for p in pool))
        else:
            errors.append("Copertina: carica l'immagine in questa PR, nella cartella static/artworks/, "
                          "con un nome che non esiste già.")
    if source:
        values["artwork"] = "pp%s.%s" % (values["folder"], IMAGE_RE.search(source).group(1).lower())
        destination = "static/artworks/" + values["artwork"]
        if in_base(destination):
            errors.append("Copertina: %s esiste già sul sito, non la sovrascrivo." % ce.code(destination))
        elif not inside(root, destination):
            errors.append("%s passa da un link simbolico, non lo scrivo." % ce.code(destination))
    if errors:
        return None, errors, notes

    text = render(values, number)
    if source and source != destination:
        os.makedirs(os.path.join(root, "static", "artworks"), exist_ok=True)
        git(root, "mv", "-f", "--", source, destination)
        notes.append("Copertina: %s spostata in %s." % (ce.code(source), ce.code(destination)))
    for path in stale + sorted(placed & added - {source, destination}):
        git(root, "rm", "-q", "--", path)
        notes.append("Rimosso il file non più usato %s." % ce.code(path))
    os.makedirs(os.path.join(root, folder), exist_ok=True)
    with open(os.path.join(root, target), "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    git(root, "add", "--", target)
    return target, errors, notes


def publish(root, number, branch):
    """Commits and pushes what is staged. Returns (short commit or None, error or None)."""
    if git(root, "diff", "--cached", "--quiet", check=False).returncode == 0:
        return None, None
    git(root, *BOT, "commit", "-q", "-m", "Write the episode file from the description of #%d." % number)
    pushed = git(root, "push", "-q", "origin", "HEAD:refs/heads/" + branch, check=False)
    if pushed.returncode:
        return None, ("Non sono riuscito a salvare il file nel branch (forse è cambiato nel frattempo): "
                      "modifica di nuovo la descrizione per riprovare.")
    return git(root, "rev-parse", "--short", "HEAD").stdout.decode().strip(), None


def can_write(api, repo, login):
    path = "/repos/%s/collaborators/%s/permission" % (repo, urllib.parse.quote(login, safe=""))
    try:
        return api("GET", path).get("permission") in ("admin", "write")
    except (OSError, ValueError):
        return False


def report(path, commit, errors, warnings, notes):
    lines = [REPORT_MARKER, "## Puntata dalla descrizione", ""]
    if not path:
        lines.append("❌ File non creato né aggiornato. Da sistemare:")
    elif commit:
        lines.append("%s %s scritto nel branch (commit %s)." %
                     ("⚠️" if errors else "✅", ce.code(path), commit))
    else:
        lines.append("%s %s è già aggiornato." % ("⚠️" if errors else "✅", ce.code(path)))
    if errors or warnings:
        lines.append("")
    lines += ["- ❌ " + m for m in errors] + ["- ⚠️ " + m for m in warnings]
    for note in notes:
        lines += ["", note]
    if path:
        lines += ["", APPROVE]
    return "\n".join(lines)[:ce.MAX_REPORT] + "\n"


def main(env=os.environ, root=ce.REPO_ROOT, api=None, probe=ce.probe_audio):
    with open(env["GITHUB_EVENT_PATH"], encoding="utf-8") as f:
        event = json.load(f)
    pull = event["pull_request"]
    repo = env["GITHUB_REPOSITORY"]
    head, base = pull["head"], pull["base"]["ref"]
    form = parse_form(pull.get("body") or "")
    if form is None or not is_filled(form):
        print("No filled episode form in the description, nothing to do.")
        return 0
    if ((head.get("repo") or {}).get("full_name") != repo
            or head["ref"] in (base, event["repository"]["default_branch"])):
        print("Only branches of this repository other than the main one are written to.")
        return 0

    api = api or pc.github_api(env["GITHUB_TOKEN"])
    number = pull["number"]
    path, commit, notes, warnings = None, None, [], []
    # Anyone can open a pull request between two existing branches of a public
    # repository, so both its author and whoever caused this run must have write access.
    if not all(can_write(api, repo, login) for login in {pull["user"]["login"], event["sender"]["login"]}):
        errors = ["Il file viene creato solo per chi ha accesso in scrittura al repository."]
    else:
        path, errors, notes = write_episode(root, form, number, base, probe)
        if path:
            commit, problem = publish(root, number, head["ref"])
            if problem:
                path, errors = None, [problem]
            else:
                found, warned = ce.check_file(os.path.join(root, path), root, probe)
                errors = [ce.code(m) for m in found]
                warnings = [ce.code(m) for m in warned]

    body = report(path, commit, errors, warnings, notes)
    print(body)
    if env.get("GITHUB_STEP_SUMMARY"):
        with open(env["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(body)
    try:
        pc.upsert(api, repo, number, body)
    except (OSError, ValueError) as error:
        print("Comment not posted (%r). The report is in the job summary." % error)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
