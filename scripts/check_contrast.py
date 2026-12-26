#!/usr/bin/env python3
"""Check text contrast of a built site in headless Chrome (WCAG AA).

Usage: check_contrast.py SITE_DIR [--scheme light|dark] [--screenshots DIR] [--json FILE]

Serves SITE_DIR on a free local port, opens the main kinds of page at desktop
and 390px widths (on the home and an episode also with the player in use:
transcript, mini bar, full-screen player), and measures the computed colour of every visible piece of
text against the background behind it. Normal text needs 4.5:1, large text
(24px, or 18.66px bold) 3:1. Text drawn over images is not measured.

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

VIEWPORTS = {"desktop": (1600, 900, False), "phone": (390, 844, True)}

PRODUCTION_URL = b"https://pointerpodcast.it"

MAC_CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

MEASURE_JS = r"""
(() => {
  const parse = value => {
    const n = (value.match(/[\d.]+/g) || [0, 0, 0, 0]).map(Number);
    return [n[0], n[1], n[2], n.length > 3 ? n[3] : 1];
  };
  const over = (top, bottom) => [0, 1, 2].map(i => top[i] * top[3] + bottom[i] * (1 - top[3]));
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
  const hex = rgb => '#' + rgb.slice(0, 3).map(v => Math.round(v).toString(16).padStart(2, '0')).join('');
  const name = el => el.tagName.toLowerCase() +
    (el.id ? '#' + el.id : '') +
    [...el.classList].map(c => '.' + c).join('');

  const results = [];
  let overImage = 0;

  const measure = (el, text, style) => {
    const chain = [];
    for (let node = el; node; node = node.parentElement) chain.unshift(node);
    let background = [255, 255, 255];
    let opacity = 1;
    let image = false;
    for (const node of chain) {
      const s = getComputedStyle(node);
      if (s.backgroundImage !== 'none') image = true;
      const colour = parse(s.backgroundColor);
      if (colour[3] > 0) {
        background = over(colour, background);
        if (colour[3] === 1) image = s.backgroundImage !== 'none';
      }
      opacity *= Number(s.opacity);
    }
    if (image || el.closest('.article-list--tile')) { overImage++; return; }
    const fg = parse(style.color);
    fg[3] *= opacity;
    const shown = over(fg, background);
    const size = parseFloat(style.fontSize);
    const large = size >= 24 || (size >= 18.66 && Number(style.fontWeight) >= 700);
    results.push({
      element: (el.parentElement ? name(el.parentElement) + ' > ' : '') + name(el),
      text: text.slice(0, 50),
      color: hex(shown),
      background: hex(background),
      size: size,
      need: large ? 3 : 4.5,
      ratio: Math.floor(ratio(shown, background) * 100) / 100,
    });
  };

  const visible = el => {
    if (!el.checkVisibility({ checkOpacity: true, checkVisibilityCSS: true })) return false;
    const box = el.getBoundingClientRect();
    return box.width > 1 && box.height > 1 && box.right > 0 && box.bottom + scrollY > 0;
  };

  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  const seen = new Set();
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    const el = node.parentElement;
    const text = node.textContent.replace(/\s+/g, ' ').trim();
    // Emoji carry their own colours.
    if (!text || !/[^\s\p{Extended_Pictographic}\p{Emoji_Component}\u200d\ufe0f]|[0-9]/u.test(text)) continue;
    // Disabled controls are exempt (WCAG 1.4.3).
    if (seen.has(el) || el.closest('script, style, noscript, svg, progress, :disabled') || !visible(el)) continue;
    seen.add(el);
    measure(el, text, getComputedStyle(el));
  }
  for (const input of document.querySelectorAll('input[placeholder], textarea[placeholder]')) {
    if (visible(input) && !input.value) {
      measure(input, 'placeholder: ' + input.placeholder, getComputedStyle(input, '::placeholder'));
    }
  }
  return { results, overImage };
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
    """One or more pages of every kind, picking real episodes and guests."""
    pages = {"home": "/", "home-page-2": "/page/2/"}
    episodes = []
    for slug in os.listdir(os.path.join(site, "p")):
        path = os.path.join(site, "p", slug, "index.html")
        number = "".join(c for c in slug.split("-")[0] if c.isdigit())
        if os.path.exists(path) and number:
            episodes.append((int(number), slug))
    if episodes:
        pages["episode"] = f"/p/{max(episodes)[1]}/"
    # Show notes with markup that has its own colours.
    for markup in ("<code", "<pre", "<blockquote", "<table"):
        for _, slug in sorted(episodes, reverse=True):
            with open(os.path.join(site, "p", slug, "index.html"), encoding="utf-8") as handle:
                if markup in handle.read():
                    pages[f"episode-with-{markup[1:]}"] = f"/p/{slug}/"
                    break
    guests_dir = os.path.join(site, "guests")
    guests = sorted(d for d in os.listdir(guests_dir) if d != "page"
                    and os.path.isdir(os.path.join(guests_dir, d))) if os.path.isdir(guests_dir) else []
    if guests:
        pages["guests"] = "/guests/"
        pages["guest"] = f"/guests/{guests[0]}/"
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
        deadline = time.time() + 30
        while time.time() < deadline:
            if self.evaluate("location.href === %s && document.readyState === 'complete'" % json.dumps(url)):
                break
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
    """Return {"page viewport": {"results": [...], "overImage": n}}."""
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
    skipped = sum(m["overImage"] for m in report.values())
    bad = failures(report)
    for group in bad:
        print(f"  {group['ratio']:>5}:1 (needs {group['need']}) {group['color']} on {group['background']}"
              f"  {group['element']}  \"{group['text']}\"  x{group['count']}"
              f" [{', '.join(group['where'][:3])}{', ...' if len(group['where']) > 3 else ''}]")
    print(f"{'FAIL' if bad else 'PASS'} contrast, {args.scheme} scheme: {len(report)} page views, "
          f"{total} texts measured, {sum(g['count'] for g in bad)} below the minimum "
          f"({len(bad)} distinct), {skipped} over images not measured")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
