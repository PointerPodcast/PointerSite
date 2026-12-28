"""Tells whether a link has a proper web address. Nothing is requested over the network.

Used by check_episodes.py (on the Markdown) and check_site.py (on the built pages).
"""
import re
from urllib.parse import urlsplit

OUR_HOSTS = ("pointerpodcast.it", "www.pointerpodcast.it")
# Addresses of the old WordPress site, which are not published any more.
OLD_PATHS = ("/podcast/", "/wp-content/")
HOST_RE = re.compile(r"(?:[\w-]+\.)+[^\W\d_][\w-]+\.?")


def url_problem(url):
    """Why this link cannot work, in Italian, or None."""
    url = url.strip()
    if url.startswith(("/", "#")):
        return None
    if re.match(r"(?:mailto:[^@\s]+@|tel:\+?\d)", url, re.I):
        return None
    if not re.match(r"https?://", url, re.I):
        if re.fullmatch(r"[\w.+-]+@[\w-]+(\.[\w-]+)+", url):
            return "link email senza mailto:"
        return "link senza https://"
    try:
        parts = urlsplit(url)
        host = parts.hostname or ""
        parts.port  # raises on "host:abc"
    except ValueError:
        return "indirizzo non valido"
    if "**" in url or re.search(r"\s", parts.netloc) or not HOST_RE.fullmatch(host):
        return "indirizzo non valido"
    if host in OUR_HOSTS and parts.path.startswith(OLD_PATHS):
        return "indirizzo del vecchio sito, usa quello nuovo (/p/...)"
    return None
