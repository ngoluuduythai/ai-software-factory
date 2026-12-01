#!/usr/bin/env python3
"""Validate the demo site. The factory runs this as its validation gate.

Usage: python3 scripts/validate_site.py [site-dir]   (default: demo-site)

Checks, all deterministic and dependency-free:
- content.json parses and has the expected shape (unique lesson ids, titles,
  boolean flags, sane readingTimeMinutes).
- The paywall invariant: every lesson video stays paywalled. A factory job
  may make lesson text public, never a video.
- Every HTML page is well formed (doctype, lang, title, balanced tags) and
  every local href/src it references exists.
- CSS braces balance; JavaScript passes `node --check` when Node is installed.

Exit code 0 when everything passes, 1 otherwise.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from html.parser import HTMLParser
from pathlib import Path

VOID_TAGS = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link",
             "meta", "source", "track", "wbr"}


class PageChecker(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.stack: list[tuple[str, int]] = []
        self.errors: list[str] = []
        self.refs: list[str] = []
        self.has_lang = False
        self.has_title = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "html" and attrs.get("lang"):
            self.has_lang = True
        if tag == "title":
            self.has_title = True
        for key in ("href", "src"):
            if attrs.get(key):
                self.refs.append(attrs[key])
        if tag not in VOID_TAGS:
            self.stack.append((tag, self.getpos()[0]))

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID_TAGS and self.stack and self.stack[-1][0] == tag:
            self.stack.pop()

    def handle_endtag(self, tag):
        if tag in VOID_TAGS:
            return
        if not self.stack or self.stack[-1][0] != tag:
            open_tag = self.stack[-1][0] if self.stack else "nothing"
            self.errors.append(f"line {self.getpos()[0]}: </{tag}> closes <{open_tag}>")
            # Recover: pop up to the matching tag if it is open at all.
            for index in range(len(self.stack) - 1, -1, -1):
                if self.stack[index][0] == tag:
                    del self.stack[index:]
                    break
            return
        self.stack.pop()


def check_content(site: Path, errors: list[str]) -> None:
    path = site / "content.json"
    if not path.exists():
        errors.append("content.json is missing")
        return
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        errors.append(f"content.json is not valid JSON: {exc}")
        return
    lessons = data.get("course", {}).get("lessons")
    if not isinstance(lessons, list) or not lessons:
        errors.append("content.json: course.lessons must be a non-empty list")
        return
    seen = set()
    for index, lesson in enumerate(lessons):
        where = f"content.json lesson #{index + 1}"
        lesson_id = lesson.get("id")
        if not lesson_id:
            errors.append(f"{where}: missing id")
        elif lesson_id in seen:
            errors.append(f"{where}: duplicate id {lesson_id!r}")
        seen.add(lesson_id)
        if not str(lesson.get("title", "")).strip():
            errors.append(f"{where}: missing title")
        if not isinstance(lesson.get("publicContent"), bool):
            errors.append(f"{where}: publicContent must be true or false")
        if lesson.get("videoPaywalled") is not True:
            errors.append(f"{where} ({lesson_id}): videoPaywalled must stay true — "
                          "videos always stay behind purchase")
        minutes = lesson.get("readingTimeMinutes")
        if minutes is not None and (not isinstance(minutes, int) or isinstance(minutes, bool)
                                    or minutes < 1):
            errors.append(f"{where}: readingTimeMinutes must be null or a positive integer")


def check_html(site: Path, errors: list[str]) -> None:
    for page in sorted(site.rglob("*.html")):
        rel = page.relative_to(site)
        text = page.read_text(encoding="utf-8")
        if not text.lstrip().lower().startswith("<!doctype html>"):
            errors.append(f"{rel}: missing <!DOCTYPE html>")
        checker = PageChecker()
        checker.feed(text)
        checker.close()
        errors.extend(f"{rel}: {e}" for e in checker.errors)
        errors.extend(f"{rel}: <{tag}> opened on line {line} is never closed"
                      for tag, line in checker.stack)
        if not checker.has_lang:
            errors.append(f"{rel}: <html> needs a lang attribute")
        if not checker.has_title:
            errors.append(f"{rel}: missing <title>")
        for ref in checker.refs:
            if ref.startswith(("http:", "https:", "mailto:", "#", "data:", "//", "javascript:")):
                continue
            path = ref.split("#")[0].split("?")[0]
            # Root-absolute links ("/styles.css") resolve against the site root.
            target = site / path.lstrip("/") if path.startswith("/") else page.parent / path
            if path and not target.exists():
                errors.append(f"{rel}: broken local reference {ref!r}")


def check_css(site: Path, errors: list[str]) -> None:
    for sheet in sorted(site.rglob("*.css")):
        text = sheet.read_text(encoding="utf-8")
        if text.count("{") != text.count("}"):
            errors.append(f"{sheet.relative_to(site)}: unbalanced braces")


def check_js(site: Path, errors: list[str], notes: list[str]) -> None:
    node = shutil.which("node")
    scripts = sorted(site.rglob("*.js"))
    if not node:
        notes.append(f"node not installed: skipped syntax check of {len(scripts)} JS file(s)")
        return
    for script in scripts:
        result = subprocess.run([node, "--check", str(script)], capture_output=True, text=True)
        if result.returncode != 0:
            errors.append(f"{script.relative_to(site)}: node --check failed\n"
                          f"{result.stderr.strip()}")


def validate(site: Path) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    notes: list[str] = []
    if not site.is_dir():
        return [f"{site} is not a directory"], notes
    check_content(site, errors)
    check_html(site, errors)
    check_css(site, errors)
    check_js(site, errors, notes)
    return errors, notes


def main(argv: list[str]) -> int:
    site = Path(argv[1] if len(argv) > 1 else "demo-site")
    errors, notes = validate(site)
    for note in notes:
        print(f"note: {note}")
    if errors:
        for error in errors:
            print(f"FAIL {error}")
        print(f"{len(errors)} problem(s) in {site}")
        return 1
    print(f"OK {site}: content, paywall invariant, HTML, CSS and JS all pass")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
