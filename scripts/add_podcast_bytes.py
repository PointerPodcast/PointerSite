#!/usr/bin/env python3
"""Write `podcast_bytes: <size>` into the frontmatter of every episode.

The size is looked up by the episode's `podcast:` file name in a "filename size" list.
Only that one line is added (or corrected); line endings are preserved.
Usage: python3 scripts/add_podcast_bytes.py [content-dir] [sizes-file]
"""
import os
import re
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FRONTMATTER_RE = re.compile(rb"\A(?:\xef\xbb\xbf)?---\r?\n.*?^---[ \t]*\r?$", re.S | re.M)
EPISODE_RE = re.compile(rb"""^type:[ \t]*["']?episode["']?[ \t]*\r?$""", re.M)
PODCAST_RE = re.compile(rb"^podcast:[ \t]*([^\r\n]*)(\r?\n)", re.M)
BYTES_RE = re.compile(rb"^podcast_bytes:[^\r\n]*", re.M)


def load_sizes(path):
    sizes = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                name, size = line.strip().rsplit(" ", 1)
                sizes[name] = int(size)
    return sizes


def add_bytes(data, sizes):
    """Return (new_data, status); status is updated, unchanged, missing or skipped."""
    match = FRONTMATTER_RE.match(data)
    if not match or not EPISODE_RE.search(match.group()):
        return data, "skipped"
    front = match.group()
    podcast = PODCAST_RE.search(front)
    name = podcast.group(1).strip().strip(b"\"'").decode("utf-8") if podcast else ""
    if not sizes.get(name):
        return data, "missing"
    line = b"podcast_bytes: %d" % sizes[name]
    if BYTES_RE.search(front):
        new_front = BYTES_RE.sub(line, front)
    else:
        new_front = front[:podcast.end()] + line + podcast.group(2) + front[podcast.end():]
    new = new_front + data[match.end():]
    return new, "unchanged" if new == data else "updated"


def main(argv):
    content = argv[0] if argv else os.path.join(REPO_ROOT, "content")
    sizes = load_sizes(argv[1] if len(argv) > 1 else os.path.join(REPO_ROOT, "tests", "records-sizes.txt"))
    counts = {"updated": 0, "unchanged": 0, "missing": 0, "skipped": 0}
    for dirpath, _, files in os.walk(content):
        for filename in sorted(files):
            if not filename.endswith(".md"):
                continue
            path = os.path.join(dirpath, filename)
            with open(path, "rb") as f:
                data = f.read()
            new, status = add_bytes(data, sizes)
            counts[status] += 1
            if status == "updated":
                with open(path, "wb") as f:
                    f.write(new)
            elif status == "missing":
                print("NO SIZE: %s" % path)
    print("updated %(updated)d, unchanged %(unchanged)d, without size %(missing)d" % counts)
    return 1 if counts["missing"] else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
