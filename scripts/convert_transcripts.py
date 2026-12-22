#!/usr/bin/env python3
"""Write content/post/<episode>/transcript.json from the transcription files.

Usage: python3 -I scripts/convert_transcripts.py SOURCE_DIR

SOURCE_DIR holds <folder>/<mp3 name>.txt files with JSON inside. An episode is
matched when the name of its front matter `podcast:` mp3 equals the name of the
.txt file, ignoring case. The source files are only read, and a transcript that
is already in the site is never deleted.

Output, one compact JSON list per episode: [[start_seconds, text], ...]
Speaker labels are dropped.
"""
import argparse
import json
import re
import sys
from pathlib import Path

POSTS = Path(__file__).resolve().parent.parent / "content" / "post"
OUTPUT_NAME = "transcript.json"


def segments(data):
    """[[start, text], ...] in reading order, with start times that never go back."""
    # "chunks", not "speakers": in some files "speakers" stops before the end.
    out = []
    previous_end = 0
    for chunk in data.get("chunks") or []:
        text = (chunk.get("text") or "").strip()
        if not text:
            continue
        start, end = chunk.get("timestamp") or (None, None)
        if start is None:
            start = previous_end
        if out:
            start = max(start, out[-1][0])  # overlapping speech
        previous_end = end if end is not None else start
        start = round(float(start), 1)
        out.append([int(start) if start.is_integer() else start, text])
    return out


def encode(lines):
    return json.dumps(lines, ensure_ascii=False, separators=(",", ":"))


def podcast_name(index_md):
    """Lower-case name, without extension, of the episode's mp3; None if it has none."""
    if not index_md.is_file():
        return None
    parts = index_md.read_text(encoding="utf-8").split("---")
    block = parts[1] if len(parts) > 2 else ""
    found = re.search(r"""^podcast:[ \t]*["']?([^"'\n]+?)["']?[ \t]*$""", block, re.M)
    return Path(found.group(1)).stem.lower() if found else None


def convert_all(source, posts):
    source, posts = Path(source), Path(posts)
    files, duplicates = {}, []
    for path in sorted(source.glob("*/*.txt")):
        key = path.stem.lower()
        if key in files:
            duplicates.append(path.relative_to(source).as_posix())
        else:
            files[key] = path
    if not files:
        raise LookupError("No transcripts found: expected <folder>/<name>.txt files")

    used, missing, empty, written = set(), [], [], 0
    for post in sorted(p for p in posts.iterdir() if p.is_dir()):
        key = podcast_name(post / "index.md")
        if key not in files:
            missing.append(post.name)
            continue
        used.add(key)
        lines = segments(json.loads(files[key].read_text(encoding="utf-8")))
        if not lines:
            empty.append(post.name)
            continue
        (post / OUTPUT_NAME).write_text(encode(lines), encoding="utf-8")
        written += 1

    return {
        "written": written,
        "without_transcript": missing,
        "empty_sources": empty,
        "unused_sources": sorted(files[k].relative_to(source).as_posix() for k in set(files) - used),
        "duplicate_sources": duplicates,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("source", help="folder with the transcription files")
    args = parser.parse_args(argv)
    try:
        report = convert_all(args.source, POSTS)
    except LookupError as error:
        sys.exit(str(error))
    for key, value in report.items():
        print("%s: %s" % (key.replace("_", " "), value))


if __name__ == "__main__":
    main()
