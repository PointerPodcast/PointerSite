#!/usr/bin/env python3
"""One-time split of episode descriptions into paragraphs at their emoji.

Usage: split_descriptions.py [--write] [content/post/*/index.md ...]

An emoji opens a new paragraph when a sentence starts right after it. One that
is followed by punctuation, by a lowercase word or by nothing stays. Only the
`description` front matter field is rewritten, as a `|` block scalar with a
blank line between paragraphs; no word is added, removed or moved. Files whose
description has no emoji, or gives a single paragraph, are not touched.
Without --write nothing is changed; either way the doubtful places are listed.

Standard library only.
"""

import argparse
import glob
import os
import re
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

_BASE = "[\U0001F170-\U0001F19A\U0001F300-\U0001FAFF\u231a\u231b\u2328\u23e9-\u23fa\u2600-\u27bf\u2b00-\u2bff]"
_MODIFIERS = "[\ufe0f\U0001F3FB-\U0001F3FF]*"
_EMOJI = (f"(?:[\U0001F1E6-\U0001F1FF]{{2}}"
          f"|{_BASE}{_MODIFIERS}(?:\u200d{_BASE}{_MODIFIERS})*)")
EMOJI_RE = re.compile(_EMOJI)
# Emoji side by side, with at most spaces between them.
RUN_RE = re.compile(f"{_EMOJI}(?:[ \u00a0]*{_EMOJI})*")

SENTENCE_END_RE = re.compile(r"[.!?…][)\]\"'”’»]*$")
NOT_A_START = ".,;:!?…)]}"


def _split_line(line):
    """Cut one line into paragraphs; return (paragraphs, doubtful places)."""
    cuts, notes = [], []
    for run in RUN_RE.finditer(line):
        before = line[:run.start()].rstrip(" \u00a0")
        after = line[run.end():].lstrip(" \u00a0")
        if not after or after[0] in NOT_A_START:
            continue  # closes a sentence, or sits inside it
        if not before:
            continue  # already at the start of the paragraph
        units = list(EMOJI_RE.finditer(run.group()))
        context = line[max(0, run.start() - 30):run.end() + 30].strip()
        boundary = bool(SENTENCE_END_RE.search(before)) or before.endswith(":")
        word = re.match(r"\w*", after).group()
        if word.islower():  # "xAI" and "iOS" are names, not the middle of a sentence
            if boundary:
                notes.append(("not split: lowercase word after the emoji", context))
        elif boundary:
            cuts.append(run.start())
            if len(units) > 1:
                notes.append(("split: several emoji open one paragraph", context))
        elif after[0].isupper():
            # "... terrificante 😨 🍿 Visto ...": the last one opens what follows.
            cuts.append(run.start() + units[-1].start())
            notes.append(("split: no punctuation before the emoji", context))
        else:
            notes.append(("not split: emoji with no punctuation before it", context))
    parts = [line[a:b].strip() for a, b in zip([0] + cuts, cuts + [len(line)])]
    return [part for part in parts if part], notes


def split_paragraphs(text):
    """Return (paragraphs, doubtful places). Existing line breaks are kept."""
    paragraphs, notes = [], []
    for line in text.split("\n"):
        parts, doubts = _split_line(line.strip())
        paragraphs += parts
        notes += doubts
    return paragraphs, notes


_ESCAPES = {"0": "\0", "a": "\a", "b": "\b", "t": "\t", "n": "\n", "v": "\v", "f": "\f",
            "r": "\r", "e": "\x1b", " ": " ", '"': '"', "/": "/", "\\": "\\"}
_HEX = {"x": 2, "u": 4, "U": 8}


def read_quoted(source, start):
    """Decode the YAML quoted scalar opening at source[start]; return (value, end)."""
    quote = source[start]
    out = []
    keep = 0  # characters written by escapes are not trimmed by line folding
    i = start + 1
    while i < len(source):
        char = source[i]
        if char == quote:
            if quote == "'" and source[i + 1:i + 2] == "'":
                out.append("'")
                i += 2
                continue
            return "".join(out), i + 1
        if char == "\\" and quote == '"':
            code = source[i + 1]
            if code == "\n":  # escaped line break: join the lines
                i += 2
                while source[i] in " \t":
                    i += 1
                continue
            if code in _HEX:
                width = _HEX[code]
                out.append(chr(int(source[i + 2:i + 2 + width], 16)))
                i += 2 + width
            else:
                out.append(_ESCAPES[code])
                i += 2
            keep = len(out)
            continue
        if char == "\n":  # folding: one break is a space, n empty lines are n breaks
            while len(out) > keep and out[-1] in (" ", "\t"):
                out.pop()
            breaks = 0
            while i < len(source) and source[i] in " \t\n":
                breaks += source[i] == "\n"
                i += 1
            out.append(" " if breaks == 1 else "\n" * (breaks - 1))
            keep = len(out)
            continue
        out.append(char)
        i += 1
    raise ValueError("unterminated quoted scalar")


def rewrite(source):
    """Return (new source, doubtful places); the source unchanged if nothing to do."""
    front = re.match(r"---[ \t]*\n(.*?\n)---[ \t]*\n", source, re.S)
    if not front:
        return source, []
    key = re.compile(r"^description:[ \t]*", re.M).search(source, front.start(1), front.end(1))
    if not key:
        return source, []
    start = key.end()
    first = source[start:start + 1]
    if first in ("", "\n", "|", ">"):
        return source, []  # empty, or already a block scalar
    if first in "\"'":
        value, end = read_quoted(source, start)
    else:
        raise ValueError("plain (unquoted) description: split it by hand")
    if source[end:source.index("\n", end)].strip():
        raise ValueError("unexpected text after the description")
    if not EMOJI_RE.search(value):
        return source, []
    paragraphs, notes = split_paragraphs(value)
    if len(paragraphs) < 2:
        return source, notes
    block = "|\n" + "\n\n".join("  " + paragraph for paragraph in paragraphs)
    return source[:start] + block + source[end:], notes


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--write", action="store_true", help="rewrite the files")
    parser.add_argument("files", nargs="*")
    args = parser.parse_args()

    files = args.files or sorted(glob.glob(os.path.join(REPO_ROOT, "content", "post", "*", "index.md")))
    changed = failed = 0
    for path in files:
        with open(path, encoding="utf-8", newline="") as handle:
            source = handle.read()
        episode = os.path.basename(os.path.dirname(path))
        try:
            result, notes = rewrite(source)
        except (ValueError, KeyError, IndexError) as error:
            print(f"ERROR {episode}: {error}")
            failed += 1
            continue
        for kind, context in notes:
            print(f"check {episode}: {kind}: …{context}…")
        if result != source:
            changed += 1
            if args.write:
                with open(path, "w", encoding="utf-8", newline="") as handle:
                    handle.write(result)
    verb = "rewritten" if args.write else "to rewrite"
    print(f"{len(files)} files, {changed} {verb}, {failed} errors")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
