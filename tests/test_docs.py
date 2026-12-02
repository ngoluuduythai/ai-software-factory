"""docs/ship-map.html is a hand-written single-file page: keep it from rotting silently."""
import re
import shutil
import subprocess
from pathlib import Path

import pytest

PAGE = Path(__file__).resolve().parent.parent / "docs" / "ship-map.html"


def test_ship_map_is_english_and_standalone():
    html = PAGE.read_text(encoding="utf-8")
    assert html.startswith("<!doctype html>") and '<html lang="en">' in html
    assert "<title>The /ship flow map</title>" in html
    # Only fonts may come from the network; everything else is inline.
    hosts = set(re.findall(r'(?:src|href)="(https?://[^/"]+)', html))
    assert hosts <= {"https://fonts.googleapis.com"}, hosts
    assert not re.search(r"[ăâđêôơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ]", html, re.I)


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_ship_map_script_parses(tmp_path):
    html = PAGE.read_text(encoding="utf-8")
    script = re.search(r"<script>(.*)</script>", html, re.S).group(1)
    js = tmp_path / "map.js"
    js.write_text(script, encoding="utf-8")
    result = subprocess.run(["node", "--check", str(js)], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_ship_map_mentions_every_installed_skill():
    html = PAGE.read_text(encoding="utf-8")
    for skill in ("grill-with-docs", "to-spec", "to-tickets", "triage", "feature", "tdd", "commit",
                  "opening-a-pr", "babysit", "shipping", "pr-review", "test", "deploy", "ship"):
        assert f'cmd: "/{skill}"' in html, skill
