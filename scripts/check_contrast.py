#!/usr/bin/env python3
"""Check text contrast of a built site in headless Chrome (WCAG AA).

Usage: check_contrast.py SITE_DIR [--scheme light|dark] [--screenshots DIR] [--json FILE]

Serves SITE_DIR on a free local port, opens the main kinds of page at desktop
and 390px widths (on the home and an episode also with the player in use:
transcript, mini bar, full-screen player), and measures the computed colour of every visible piece of
text (also ::before/::after text, placeholders and field values) against the
background behind it. Normal text needs 4.5:1, large text (24px, or 18.66px
bold) 3:1. It also fails when a page view has fewer than MIN_TEXTS texts, when a
colour cannot be read, and when text is over an image or gradient, because that
cannot be measured (the archive tiles are the one accepted exception).

Not checked: the archive tiles; hover and focus states; SVG text, emoji, list
markers and disabled controls; backgrounds drawn by anything other than the
text's ancestors and pseudo-element (positioned boxes, box shadows, images on
pseudo-elements, canvas, iframes); images in a position:fixed box behind text
outside that box; filters, blend modes, text shadows and
-webkit-text-fill-color; content that is only in an iframe or shadow root.

Standard library only: Chrome is driven over --remote-debugging-pipe.
Set CHROME_PATH if the browser is not found.
"""

import argparse
import base64
import fcntl
import functools
import http.server
import json
import os
import shutil
import signal
import sys
import tempfile
import threading
import time
from urllib.parse import quote

VIEWPORTS = {"desktop": (1600, 900, False), "phone": (390, 844, True)}

PRODUCTION_URL = b"https://pointerpodcast.it"

MAC_CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

LOAD_TIMEOUT = 30

# The barest page (the 404) has well over this: fewer means it was not really measured.
MIN_TEXTS = 10

MEASURE_JS = r"""
(() => {
  // A canvas does the compositing, so every CSS colour syntax works (rgb, oklch,
  // color() from color-mix...). One it does not understand is an error.
  const context = document.createElement('canvas').getContext('2d', { willReadFrequently: true });
  const use = colour => {
    context.fillStyle = '#000';
    context.fillStyle = colour;
    const first = context.fillStyle;
    context.fillStyle = '#fff';
    context.fillStyle = colour;
    if (context.fillStyle !== first) throw new Error('cannot parse colour: ' + colour);
  };
  const cache = new Map();
  const memo = (key, make) => {
    if (!cache.has(key)) cache.set(key, make());
    return cache.get(key);
  };
  const alphaOf = colour => memo('alpha ' + colour, () => {
    context.clearRect(0, 0, 1, 1);
    use(colour);
    context.fillRect(0, 0, 1, 1);
    return context.getImageData(0, 0, 1, 1).data[3] / 255;
  });
  // Layers are [colour, opacity], bottom first, over white.
  const composite = layers => memo(JSON.stringify(layers), () => {
    context.fillStyle = '#fff';
    context.fillRect(0, 0, 1, 1);
    for (const [colour, opacity] of layers) {
      use(colour);
      context.globalAlpha = opacity;
      context.fillRect(0, 0, 1, 1);
      context.globalAlpha = 1;
    }
    return Array.from(context.getImageData(0, 0, 1, 1).data.slice(0, 3));
  });
  const luminance = rgb => {
    const [r, g, b] = rgb.map(v => {
      v /= 255;
      return v <= 0.04045 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
    });
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  };
  const ratio = (a, b) => {
    const [x, y] = [luminance(a), luminance(b)];
    return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05);
  };
  const hex = rgb => '#' + rgb.map(v => v.toString(16).padStart(2, '0')).join('');
  const name = el => el.tagName.toLowerCase() +
    (el.id ? '#' + el.id : '') +
    [...el.classList].map(c => '.' + c).join('');

  const results = [];
  const unmeasured = [];
  let tiles = 0;

  const visible = el => {
    if (!el.checkVisibility({ checkOpacity: true, checkVisibilityCSS: true })) return false;
    const box = el.getBoundingClientRect();
    return box.width > 1 && box.height > 1 && box.right > 0 && box.bottom + scrollY > 0;
  };

  // Is there an <img> or <video> under the text, inside the box that paints its background?
  const media = [...document.querySelectorAll('img, video')].filter(visible)
    .map(el => ({ el, box: el.getBoundingClientRect() }));
  const pinned = el => {
    while (el && getComputedStyle(el).position !== 'fixed') el = el.parentElement;
    return el;
  };
  const overlap = (a, b) => Math.min(a.right, b.right) - Math.max(a.left, b.left) > 2 &&
    Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 2;
  // What scrolling or clipping ancestors leave of a box.
  const clip = (el, box) => {
    let { left, top, right, bottom } = box;
    for (let node = el; node && node !== document.body; node = node.parentElement) {
      const s = getComputedStyle(node);
      if (s.overflowX === 'visible' && s.overflowY === 'visible') continue;
      const outer = node.getBoundingClientRect();
      left = Math.max(left, outer.left);
      top = Math.max(top, outer.top);
      right = Math.min(right, outer.right);
      bottom = Math.min(bottom, outer.bottom);
    }
    return { left, top, right, bottom };
  };
  const onMedia = (el, base, boxes) => media.some(({ el: image, box }) =>
    base.contains(image) && boxes.some(b => overlap(b, box) && overlap(clip(el, b), box)) &&
    pinned(image) === pinned(el));

  const range = document.createRange();
  const textBoxes = el => [...el.childNodes].filter(n => n.nodeType === Node.TEXT_NODE).flatMap(n => {
    range.selectNodeContents(n);
    return [...range.getClientRects()];
  });

  // `pseudo` is the style of the pseudo-element holding the text, if it is in one.
  const measure = (el, text, pseudo, boxes) => {
    const styles = [];
    for (let node = el; node; node = node.parentElement) styles.unshift([node, getComputedStyle(node)]);
    if (pseudo) styles.push([el, pseudo]);
    let layers = [];
    let opacity = 1;
    let image = false;
    let base = document.documentElement;
    for (const [node, s] of styles) {
      if (s.backgroundImage !== 'none') image = true;
      const alpha = alphaOf(s.backgroundColor);
      if (alpha === 1) {
        layers = [];
        image = s.backgroundImage !== 'none';
        base = node;
      }
      if (alpha > 0) layers.push([s.backgroundColor, 1]);
      opacity *= Number(s.opacity);
    }
    const element = (el.parentElement ? name(el.parentElement) + ' > ' : '') + name(el);
    if (el.closest('.article-list--tile')) { tiles++; return; }
    if (image || (media.length && onMedia(el, base, boxes()))) {
      unmeasured.push({ element, text: text.slice(0, 50) });
      return;
    }
    const style = pseudo || styles[styles.length - 1][1];
    const background = composite(layers);
    const shown = composite([...layers, [style.color, opacity]]);
    const size = parseFloat(style.fontSize);
    const large = size >= 24 || (size >= 18.66 && Number(style.fontWeight) >= 700);
    results.push({
      element,
      text: text.slice(0, 50),
      color: hex(shown),
      background: hex(background),
      size: size,
      need: large ? 3 : 4.5,
      ratio: Math.floor(ratio(shown, background) * 100) / 100,
    });
  };

  // Emoji carry their own colours.
  const readable = text => /[^\s\p{Extended_Pictographic}\p{Emoji_Component}\u200d\ufe0f]|[0-9]/u.test(text);
  // Disabled controls are exempt (WCAG 1.4.3).
  const exempt = el => el.closest('script, style, noscript, svg, progress, :disabled');

  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  const seen = new Set();
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    const el = node.parentElement;
    const text = node.textContent.replace(/\s+/g, ' ').trim();
    if (!readable(text) || seen.has(el) || exempt(el) || el.closest('textarea') || !visible(el)) continue;
    seen.add(el);
    measure(el, text, null, () => textBoxes(el));
  }

  for (const el of document.body.querySelectorAll('*')) {
    for (const which of ['::before', '::after']) {
      const s = getComputedStyle(el, which);
      if (s.content === 'none' || s.content === 'normal') continue;
      const content = s.content.replace(/url\("(\\.|[^"\\])*"\)/g, '');
      const text = (content.match(/"(\\.|[^"\\])*"/g) || []).map(q => q.slice(1, -1)).join('') +
        (/counters?\(/.test(content) ? '0' : '');
      if (!readable(text) || s.display === 'none' || s.visibility !== 'visible' || s.opacity === '0' ||
          exempt(el) || !visible(el)) continue;
      measure(el, which + ' ' + text, s, () => [el.getBoundingClientRect()]);
    }
  }

  for (const field of document.querySelectorAll('input, textarea, select')) {
    if (/^(hidden|checkbox|radio|range|color|file|image)$/.test(field.type) || exempt(field) || !visible(field)) continue;
    const boxes = () => [field.getBoundingClientRect()];
    const value = field.tagName === 'SELECT' ? field.selectedOptions[0]?.text : field.value;
    if (value) {
      if (readable(value)) measure(field, 'value: ' + value, null, boxes);
    } else if (field.placeholder) {
      measure(field, 'placeholder: ' + field.placeholder, getComputedStyle(field, '::placeholder'), boxes);
    }
  }
  return { results, unmeasured, tiles };
})()
"""


# Pages whose player is also used before measuring.
PLAYER_PAGES = ("home", "episode")

# What only shows once the player is used, in order. Each step returns false when
# the page has nothing to show for it (an episode without a transcript).
PLAYER_STATES = [
    # The audio host is unreachable here, so this also shows the error message.
    ("playing", """
        if (!$('.main [data-pp-action="toggle"]')) return false;
        $('.main [data-pp-action="toggle"]').click();
        await until(() => $('.main [data-pp="error"]:not([hidden])'));
    """),
    ("drawer", """
        if (!$('.main [data-pp-action="drawer"]')) return false;
        $('.main [data-pp-action="drawer"]').click();
        await search('.main .pp-drawer');
    """),
    ("mini", """
        if (!$('.main [data-pp-action="toggle"]')) return false;
        scrollTo(0, document.documentElement.scrollHeight);
        await until(() => !$('.pp-mini').hidden);
    """),
    ("panel", """
        if ($('.pp-mini').hidden || $('[data-pp-action="mini-tx"]').hidden) return false;
        $('[data-pp-action="mini-tx"]').click();
        await search('.pp-panel');
    """),
    ("overlay", """
        if ($('.pp-mini').hidden) return false;
        $('[data-pp-action="open-player"]').click();
        await until(() => !$('.pp-overlay').hidden);
    """),
    ("overlay-transcript", """
        if ($('.pp-overlay').hidden || $('.pp-overlay').classList.contains('has-no-tx')) return false;
        $('[data-pp-action="tab-tx"]').click();
        await search('.pp-overlay');
    """),
]

# Searching in a transcript shows the highlighted matches and the way back.
STATE_JS = """
(async () => {
  const $ = s => document.querySelector(s);
  const until = test => new Promise((done, fail) => {
    const start = Date.now();
    (function poll() {
      if (test()) done();
      else if (Date.now() - start > 10000) fail(new Error('not reached: ' + test));
      else setTimeout(poll, 50);
    })();
  });
  const search = async scope => {
    await until(() => $(scope + ' .pp-line'));
    const input = $(scope + ' input[type="search"]');
    input.value = 'che';
    input.dispatchEvent(new Event('input', { bubbles: true }));
    await until(() => $(scope + ' mark.is-on'));
  };
  %s
  return true;
})()
"""


def find_chrome():
    candidates = [os.environ.get("CHROME_PATH"), shutil.which("google-chrome"),
                  shutil.which("chromium"), shutil.which("chromium-browser"), MAC_CHROME]
    for path in candidates:
        if path and os.path.exists(path):
            return path
    raise SystemExit("Chrome not found: set CHROME_PATH")


class Chrome:
    """A headless Chrome spoken to over the DevTools pipe (fds 3 and 4)."""

    def __init__(self, allow=()):
        self.profile = tempfile.mkdtemp(prefix="contrast-chrome-")
        to_chrome_r, to_chrome_w = os.pipe()
        from_chrome_r, from_chrome_w = os.pipe()
        # Keep the child's ends clear of the 3/4 they are about to be copied to.
        child_in = fcntl.fcntl(to_chrome_r, fcntl.F_DUPFD_CLOEXEC, 10)
        child_out = fcntl.fcntl(from_chrome_w, fcntl.F_DUPFD_CLOEXEC, 10)
        os.close(to_chrome_r)
        os.close(from_chrome_w)
        chrome = find_chrome()
        args = [chrome, "--headless=new", "--remote-debugging-pipe", "--no-first-run",
                "--disable-gpu", "--hide-scrollbars", f"--user-data-dir={self.profile}",
                # Only the local server is reachable: no analytics, fonts or comments.
                "--host-resolver-rules=" + ", ".join(
                    ["MAP * ~NOTFOUND"] + [f"EXCLUDE {host}" for host in ("127.0.0.1", *allow)]),
                "about:blank"]
        if os.environ.get("CI"):
            args.insert(1, "--no-sandbox")
        devnull = os.open(os.devnull, os.O_RDWR)
        self.pid = os.posix_spawn(chrome, args, os.environ, file_actions=[
            (os.POSIX_SPAWN_DUP2, devnull, 1), (os.POSIX_SPAWN_DUP2, devnull, 2),
            (os.POSIX_SPAWN_DUP2, child_in, 3), (os.POSIX_SPAWN_DUP2, child_out, 4)])
        for fd in (child_in, child_out, devnull):
            os.close(fd)
        self.writer, self.reader = to_chrome_w, from_chrome_r
        self.buffer = b""
        self.last_id = 0
        self.events = []
        signal.signal(signal.SIGALRM, self._timeout)

    @staticmethod
    def _timeout(*_):
        raise TimeoutError("Chrome did not answer")

    def _read(self):
        while b"\0" not in self.buffer:
            chunk = os.read(self.reader, 1 << 16)
            if not chunk:
                raise RuntimeError("Chrome closed the connection")
            self.buffer += chunk
        message, self.buffer = self.buffer.split(b"\0", 1)
        return json.loads(message)

    def call(self, method, params=None, session=None):
        self.last_id += 1
        message = {"id": self.last_id, "method": method, "params": params or {}}
        if session:
            message["sessionId"] = session
        data = json.dumps(message).encode() + b"\0"
        while data:
            data = data[os.write(self.writer, data):]
        signal.alarm(60)
        try:
            while True:
                reply = self._read()
                if reply.get("id") == self.last_id:
                    if "error" in reply:
                        raise RuntimeError(f"{method}: {reply['error']}")
                    return reply["result"]
        finally:
            signal.alarm(0)

    def close(self):
        try:
            self.call("Browser.close")
        except (RuntimeError, TimeoutError, OSError):
            os.kill(self.pid, signal.SIGKILL)
        os.waitpid(self.pid, 0)
        shutil.rmtree(self.profile, ignore_errors=True)


def serve(directory):
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            path = self.translate_path(self.path)
            if os.path.isdir(path) and self.path.split("?")[0].endswith("/"):
                path = os.path.join(path, "index.html")
            if not path.endswith((".html", ".json")) or not os.path.isfile(path):
                return super().do_GET()
            # Point the production URLs (artworks, search index) at this server.
            with open(path, "rb") as handle:
                body = handle.read().replace(
                    PRODUCTION_URL, f"http://127.0.0.1:{self.server.server_address[1]}".encode())
            self.send_response(200)
            self.send_header("Content-Type", self.guess_type(path) + "; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = http.server.ThreadingHTTPServer(
        ("127.0.0.1", 0), functools.partial(Quiet, directory=directory))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def default_pages(site):
    """One or more pages of every kind, picking real episodes and guests.

    Values are URL paths, percent-encoded.
    """
    pages = {"home": "/", "home-page-2": "/page/2/"}
    episodes = []
    for slug in os.listdir(os.path.join(site, "p")):
        path = os.path.join(site, "p", slug, "index.html")
        number = "".join(c for c in slug.split("-")[0] if c.isdigit())
        if os.path.exists(path) and number:
            episodes.append((int(number), slug))
    # The newest episode with a transcript, or the transcript colours go unchecked.
    for _, slug in sorted(episodes, reverse=True):
        with open(os.path.join(site, "p", slug, "index.html"), encoding="utf-8") as handle:
            if 'data-pp-action="drawer"' in handle.read():
                pages["episode"] = f"/p/{quote(slug)}/"
                break
    if episodes and "episode" not in pages:
        raise RuntimeError("no episode has a transcript: its colours cannot be checked")
    # Show notes with markup that has its own colours.
    for markup in ("<code", "<pre", "<blockquote", "<table"):
        for _, slug in sorted(episodes, reverse=True):
            with open(os.path.join(site, "p", slug, "index.html"), encoding="utf-8") as handle:
                if markup in handle.read():
                    pages[f"episode-with-{markup[1:]}"] = f"/p/{quote(slug)}/"
                    break
    guests_dir = os.path.join(site, "guests")
    guests = sorted(d for d in os.listdir(guests_dir) if d != "page"
                    and os.path.isdir(os.path.join(guests_dir, d))) if os.path.isdir(guests_dir) else []
    if guests:
        pages["guests"] = "/guests/"
        pages["guest"] = f"/guests/{quote(guests[0])}/"
    for name, url in [
        ("chi-siamo", "/chi-siamo/"), ("il-pointerpodcast", "/il-pointerpodcast/"),
        ("supportaci", "/supportaci/"), ("amazon", "/amazon/"), ("init", "/init/"),
        ("archives", "/archives/"), ("search", "/search/?keyword=docker"),
        ("categories", "/categories/"), ("category", "/categories/podcast/"),
        ("tags", "/tags/"), ("404", "/404.html"),
    ]:
        if os.path.exists(os.path.join(site, url.split("?")[0].lstrip("/"), "")
                          if url.split("?")[0].endswith("/") else os.path.join(site, url.lstrip("/"))):
            pages[name] = url
    return pages


class Page:
    def __init__(self, chrome, scheme, viewport):
        width, height, mobile = VIEWPORTS[viewport]
        self.chrome = chrome
        target = chrome.call("Target.createTarget", {"url": "about:blank"})["targetId"]
        self.target = target
        self.session = chrome.call(
            "Target.attachToTarget", {"targetId": target, "flatten": True})["sessionId"]
        self.send("Page.enable")
        self.send("Emulation.setDeviceMetricsOverride", {
            "width": width, "height": height, "deviceScaleFactor": 1, "mobile": mobile})
        # The same switch the theme's toggle stores.
        self.send("Page.addScriptToEvaluateOnNewDocument", {
            "source": f"localStorage.setItem('StackColorScheme', '{scheme}')"})

    def send(self, method, params=None):
        return self.chrome.call(method, params, self.session)

    def evaluate(self, expression):
        reply = self.send("Runtime.evaluate", {
            "expression": expression, "returnByValue": True, "awaitPromise": True})
        if "exceptionDetails" in reply:
            raise RuntimeError(reply["exceptionDetails"])
        return reply["result"].get("value")

    def open(self, url):
        self.send("Page.navigate", {"url": url})
        deadline = time.monotonic() + LOAD_TIMEOUT
        while not self.evaluate(
                "location.href === %s && document.readyState === 'complete'" % json.dumps(url)):
            if time.monotonic() >= deadline:
                raise TimeoutError(f"{url} did not finish loading in {LOAD_TIMEOUT} s")
            time.sleep(0.1)
        self.evaluate("""(() => {
          const style = document.createElement('style');
          style.textContent = '*, *::before, *::after { transition: none !important; animation: none !important; }';
          document.head.appendChild(style);
          const images = [...document.images].filter(i => i.loading !== 'lazy' && !i.complete)
            .map(i => new Promise(done => { i.onload = i.onerror = done; }));
          return Promise.all(images).then(() => new Promise(done => setTimeout(done, 700)));
        })()""")

    def screenshot(self, path, full=False):
        params = {"format": "png"}
        if full:
            size = self.send("Page.getLayoutMetrics")["cssContentSize"]
            params["captureBeyondViewport"] = True
            params["clip"] = {"x": 0, "y": 0, "width": size["width"],
                              "height": min(size["height"], 4000), "scale": 1}
        data = self.send("Page.captureScreenshot", params)["data"]
        with open(path, "wb") as handle:
            handle.write(base64.b64decode(data))

    def close(self):
        self.chrome.call("Target.closeTarget", {"targetId": self.target})


def check(site, scheme="light", screenshots=None, pages=None):
    """Return {"page viewport": {"results": [...], "unmeasured": [...], "tiles": n}}."""
    server = serve(site)
    base = f"http://127.0.0.1:{server.server_address[1]}"
    # Screenshots also need the player's icons, which Plyr loads from its CDN.
    chrome = Chrome(allow=("cdn.plyr.io",) if screenshots else ())
    report = {}
    try:
        for viewport in VIEWPORTS:
            for name, url in (pages or default_pages(site)).items():
                page = Page(chrome, scheme, viewport)
                page.open(base + url)
                if screenshots:
                    page.screenshot(os.path.join(screenshots, f"{scheme}-{viewport}-{name}.png"), full=True)
                if viewport == "phone":  # measure the menu entries too
                    page.evaluate("document.getElementById('main-menu')?.classList.add('show')")
                measured = page.evaluate(MEASURE_JS)
                actual = page.evaluate("document.body.dataset.scheme")
                if actual != scheme:
                    raise RuntimeError(f"{url}: expected the {scheme} scheme, got {actual}")
                report[f"{name} {viewport}"] = measured
                for state, script in PLAYER_STATES if name in PLAYER_PAGES else []:
                    if not page.evaluate(STATE_JS % script):
                        continue
                    if screenshots:
                        page.screenshot(os.path.join(screenshots, f"{scheme}-{viewport}-{name}-{state}.png"))
                    report[f"{name} {viewport} {state}"] = page.evaluate(MEASURE_JS)
                page.close()
    finally:
        chrome.close()
        server.shutdown()
        server.server_close()
    return report


def failures(report):
    """Group failing texts by element and colours."""
    groups = {}
    for where, measured in report.items():
        for item in measured["results"]:
            if item["ratio"] < item["need"]:
                key = (item["element"], item["color"], item["background"])
                group = groups.setdefault(key, {**item, "where": [], "count": 0})
                group["count"] += 1
                if where not in group["where"]:
                    group["where"].append(where)
    return sorted(groups.values(), key=lambda g: g["ratio"])


def problems(report):
    """What makes the check itself unreliable: too few texts, or text it cannot measure."""
    found = []
    over_image = {}
    for where, measured in report.items():
        count = len(measured["results"])
        if count < MIN_TEXTS:
            found.append(f"{where}: only {count} texts measured (expected at least {MIN_TEXTS})")
        for item in measured["unmeasured"]:
            over_image.setdefault((item["element"], item["text"]), {})[where] = True
    for (element, text), where in over_image.items():
        found.append(f"text over an image or gradient cannot be measured: {element}  \"{text}\""
                     f" [{', '.join(list(where)[:3])}{', ...' if len(where) > 3 else ''}]")
    return found


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("site")
    parser.add_argument("--scheme", choices=["light", "dark"], default="light")
    parser.add_argument("--screenshots", help="directory for full-page screenshots")
    parser.add_argument("--json", help="write every measurement to this file")
    args = parser.parse_args()

    if args.screenshots:
        os.makedirs(args.screenshots, exist_ok=True)
    report = check(os.path.abspath(args.site), args.scheme, args.screenshots)
    if args.json:
        with open(args.json, "w", encoding="utf-8") as handle:
            json.dump(report, handle, ensure_ascii=False, indent=1)
    total = sum(len(m["results"]) for m in report.values())
    tiles = sum(m["tiles"] for m in report.values())
    bad = failures(report)
    broken = problems(report)
    for line in broken[:20]:
        print(f"  {line}")
    if len(broken) > 20:
        print(f"  ... and {len(broken) - 20} more")
    for group in bad:
        print(f"  {group['ratio']:>5}:1 (needs {group['need']}) {group['color']} on {group['background']}"
              f"  {group['element']}  \"{group['text']}\"  x{group['count']}"
              f" [{', '.join(group['where'][:3])}{', ...' if len(group['where']) > 3 else ''}]")
    print(f"{'FAIL' if bad or broken else 'PASS'} contrast, {args.scheme} scheme: {len(report)} page views, "
          f"{total} texts measured, {sum(g['count'] for g in bad)} below the minimum "
          f"({len(bad)} distinct), {len(broken)} other problems, {tiles} archive tile texts not measured")
    return 1 if bad or broken else 0


if __name__ == "__main__":
    sys.exit(main())
