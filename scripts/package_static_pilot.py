"""Validate and package only the RRF static editorial pilot (stdlib only)."""
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit
from xml.etree import ElementTree as ET
import json
import zipfile

ROOT = Path(__file__).resolve().parents[1] / "static-pilot"
BASE = "https://readreviewfirst.com"
PAGES = {"/": "index.html", "/methodology/": "methodology/index.html",
         "/guides/redmi-watch-6-offline-music/": "guides/redmi-watch-6-offline-music/index.html",
         "/guides/frameo-digital-photo-frame-subscription/": "guides/frameo-digital-photo-frame-subscription/index.html",
         "/guides/custom-temporary-tattoo-duration/": "guides/custom-temporary-tattoo-duration/index.html"}
EXPECTED = set(PAGES.values()) | {"assets/site.css", "evidence.json", "robots.txt", "sitemap.xml"}

class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.h1 = 0
        self.ids = set()
        self.links = []
        self.canonical = None
        self.schema = []
        self.read_schema = False
        self.viewport = False
    def handle_starttag(self, tag, attrs):
        d = dict(attrs)
        if tag == "h1":
            self.h1 += 1
        if "id" in d:
            assert d["id"] not in self.ids
            self.ids.add(d["id"])
        if tag == "link" and d.get("rel") == "canonical":
            self.canonical = d["href"]
        if tag == "meta" and d.get("name") == "viewport":
            self.viewport = True
        if tag == "a":
            self.links.append(d.get("href"))
        if tag == "script":
            assert d.get("type") == "application/ld+json" and "src" not in d
            self.read_schema = True
    def handle_data(self, data):
        if self.read_schema:
            self.schema.append(data)
    def handle_endtag(self, tag):
        if tag == "script":
            self.read_schema = False

def main():
    pages = {}
    for route, rel in PAGES.items():
        p = Page()
        p.feed((ROOT / rel).read_text(encoding="utf-8"))
        assert p.h1 == 1 and p.viewport and p.canonical == BASE + route, rel
        assert json.loads("".join(p.schema))["@context"] == "https://schema.org"
        pages[route] = p
    for route, page in pages.items():
        for href in page.links:
            assert href
            u = urlsplit(href)
            if href.startswith("#"):
                assert u.fragment in page.ids, (route, href)
            elif not u.scheme:
                dest = u.path
                assert dest in pages or dest.lstrip("/") in EXPECTED, (route, href)
                if u.fragment:
                    assert u.fragment in pages[dest].ids
            else:
                assert u.scheme == "https" and u.hostname, (route, href)
    e = json.loads((ROOT / "evidence.json").read_text())
    assert e["affiliateLinksActive"] is False
    assert len(e["articles"]) == len(PAGES) - 2
    assert {a["url"] for a in e["articles"]} == {BASE + r for r in PAGES if r.startswith("/guides/")}
    for article in e["articles"]:
        allowed = {s["url"] for s in article["sources"]}
        assert all(set(c["sources"]) <= allowed for c in article["claims"])
        assert all(c["sources"] or c["status"] == "not_established" for c in article["claims"])
    urls = {e.text for e in ET.parse(ROOT / "sitemap.xml").getroot().iter("{http://www.sitemaps.org/schemas/sitemap/0.9}loc")}
    assert urls == {BASE + r for r in PAGES}
    actual = {str(f.relative_to(ROOT)) for f in ROOT.rglob("*") if f.is_file() and f.name != "DEPLOYMENT.md"}
    assert actual == EXPECTED, actual ^ EXPECTED
    release = ROOT.parent / "release" / "rrf-static-pilot.zip"
    release.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(release, "w", zipfile.ZIP_DEFLATED) as z:
        for rel in sorted(EXPECTED):
            z.write(ROOT / rel, rel)
    with zipfile.ZipFile(release) as z:
        assert set(z.namelist()) == EXPECTED and z.testzip() is None
    print(f"Validated {len(PAGES)} HTML pages, internal links, metadata, evidence and ZIP:", release)
if __name__ == "__main__":
    main()
