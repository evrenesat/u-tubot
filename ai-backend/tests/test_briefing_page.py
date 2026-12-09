"""The briefing template is served static, with the page policy, and its fixture pictures are the only assets."""

from __future__ import annotations

import re
from pathlib import Path

from tests.conftest import anon_client

BRIEFING = Path(__file__).parents[1] / "src" / "utubot" / "web" / "ui" / "briefing"


async def test_briefing_page_is_served_static_with_the_page_policy(env):
    page = await anon_client(env).get("/briefing/")
    assert page.status_code == 200 and "text/html" in page.headers["content-type"]
    csp = page.headers["content-security-policy"]
    assert "script-src 'self'" in csp and "style-src 'self'" in csp and "default-src 'none'" in csp
    assert "unsafe-inline" not in csp and "frame-ancestors 'none'" in csp
    html = page.text
    assert not re.search(r"<script(?![^>]*\bsrc=)", html), "inline script"
    assert "<style" not in html and not re.search(r"\sstyle=", html)
    assert not re.search(r"\son[a-z]+\s*=", html), "inline event handler"
    assert 'src="/ui/briefing/js/main.js"' in html and 'href="/ui/briefing/briefing.css"' in html


async def test_briefing_assets_and_fixture_are_served(env):
    anon = anon_client(env)
    for url, kind in (
        ("/ui/briefing/js/main.js", "text/javascript"),
        ("/ui/briefing/js/model.js", "text/javascript"),
        ("/ui/briefing/js/render.js", "text/javascript"),
        ("/ui/briefing/briefing.css", "text/css"),
        ("/ui/briefing/fixtures/demo.json", "application/json"),
        ("/ui/briefing/fixtures/img/dune.png", "image/png"),
    ):
        res = await anon.get(url)
        assert res.status_code == 200, url
        assert res.headers["content-type"].split(";")[0] == kind, url
    for picture in sorted((BRIEFING / "fixtures" / "img").glob("*.png")):
        assert (await anon.get(f"/ui/briefing/fixtures/img/{picture.name}")).status_code == 200


def test_fixture_has_every_page_type_and_only_local_pictures():
    import json

    demo = json.loads((BRIEFING / "fixtures" / "demo.json").read_text())
    types = {page["type"] for page in demo["pages"]}
    assert types == {
        "cover",
        "text",
        "quote",
        "image",
        "gallery",
        "numbers",
        "timeline",
        "video",
        "related",
        "sources",
    }
    urls = re.findall(r'"url":\s*"([^"]+)"', json.dumps(demo))
    assert urls and all(url.startswith("/ui/briefing/fixtures/img/") for url in urls)
