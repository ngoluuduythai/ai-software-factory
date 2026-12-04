#!/usr/bin/env python3
"""Smoke-test the demo site over HTTP: locally before merge, live after deploy.

Usage:
    python3 scripts/smoke_test.py --serve demo-site          # serve locally, then test
    python3 scripts/smoke_test.py https://owner.github.io/repo/ --retries 10
    python3 scripts/smoke_test.py URL --expect-404-page      # deployed host serves 404.html

Checks:
- the index page answers 200 and has a <title>;
- styles.css and app.js answer 200;
- content.json answers 200, parses, has lessons, and every video is still
  paywalled (the business invariant must hold in production too);
- with --expect-404-page: a missing URL answers 404 with a "not found" page.

Retries cover CDN propagation right after a deploy. Exit 0 on success.
"""

from __future__ import annotations

import argparse
import contextlib
import functools
import http.server
import json
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

USER_AGENT = "factory-smoke-test/1.0"


def fetch(url: str, timeout: float = 15) -> tuple[int, str]:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT,
                                                   "Cache-Control": "no-cache"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", "replace")


def check_site(base: str, expect_404_page: bool) -> list[str]:
    base = base if base.endswith("/") else base + "/"
    errors: list[str] = []

    status, body = fetch(base)
    if status != 200:
        errors.append(f"GET {base} -> {status}, expected 200")
    elif "<title>" not in body.lower():
        errors.append(f"GET {base}: no <title> in the page")

    for asset in ("styles.css", "app.js"):
        status, _ = fetch(base + asset)
        if status != 200:
            errors.append(f"GET {base + asset} -> {status}, expected 200")

    status, body = fetch(base + "content.json")
    if status != 200:
        errors.append(f"GET {base}content.json -> {status}, expected 200")
    else:
        try:
            lessons = json.loads(body)["course"]["lessons"]
            if not lessons:
                errors.append("content.json has no lessons")
            unpaywalled = [lesson.get("id") for lesson in lessons
                           if lesson.get("videoPaywalled") is not True]
            if unpaywalled:
                errors.append(f"videos served without paywall: {', '.join(map(str, unpaywalled))}")
        except (ValueError, KeyError, TypeError) as exc:
            errors.append(f"content.json is not valid course data: {exc}")

    if expect_404_page:
        missing = f"{base}this-page-does-not-exist-{uuid.uuid4().hex[:8]}"
        status, body = fetch(missing)
        if status != 404:
            errors.append(f"GET {missing} -> {status}, expected 404")
        elif "not found" not in body.lower() or "styles.css" not in body:
            # A host's generic error page says "not found" too; the site's own
            # 404 page is the one that loads the site's stylesheet.
            errors.append("the 404 response is not the site's own 'not found' page")
    return errors


@contextlib.contextmanager
def serve(directory: str):
    handler = functools.partial(QuietHandler, directory=directory)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}/"
    finally:
        server.shutdown()
        server.server_close()


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args) -> None:  # keep test output readable
        pass

    def send_error(self, code, message=None, explain=None):
        """Answer a missing path with the site's 404.html, as GitHub Pages does."""
        page = Path(self.directory) / "404.html"
        if code != 404 or not page.is_file():
            return super().send_error(code, message, explain)
        body = page.read_bytes()
        self.send_response(404)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)


def run(base: str, expect_404_page: bool, retries: int, delay: float) -> int:
    for attempt in range(1, retries + 2):
        try:
            errors = check_site(base, expect_404_page)
        except (urllib.error.URLError, OSError) as exc:
            errors = [f"could not reach {base}: {exc}"]
        if not errors:
            print(f"✓ smoke test passed: {base}")
            return 0
        if attempt <= retries:
            print(f"… attempt {attempt} failed ({errors[0]}); retrying in {delay:g}s")
            time.sleep(delay)
    print(f"✗ smoke test failed: {base}")
    for error in errors:
        print(f"  - {error}")
    return 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Smoke-test the demo site over HTTP.")
    parser.add_argument("url", nargs="?", help="base URL of the deployed site")
    parser.add_argument("--serve", metavar="DIR", help="serve DIR locally and test that")
    parser.add_argument("--expect-404-page", action="store_true")
    parser.add_argument("--retries", type=int, default=0)
    parser.add_argument("--delay", type=float, default=10)
    args = parser.parse_args(argv)
    if bool(args.url) == bool(args.serve):
        parser.error("give either a URL or --serve DIR")
    if args.serve:
        with serve(args.serve) as base:
            return run(base, args.expect_404_page, args.retries, args.delay)
    return run(args.url, args.expect_404_page, args.retries, args.delay)


if __name__ == "__main__":
    sys.exit(main())
