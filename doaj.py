#!/usr/bin/env python3
"""DOAJ article metadata XML for one issue (SPEC §10.2, M7). Written to _deposits/doaj-<slug>.xml.

Usage: python doaj.py 1-1 [--out DIR]

This generates a records document in DOAJ's article-metadata shape (one <record> per article). It does
not upload anything. Check the element names against DOAJ's current XML documentation before the first
upload: this was written without network access to confirm the live schema.
"""
import argparse
import sys
from pathlib import Path
from xml.sax.saxutils import escape

from crossref import article_doi, issue_articles
from records import ROOT, load_yaml


def _el(tag, value):
    return f"<{tag}>{escape(str(value))}</{tag}>" if value not in (None, "", []) else ""


def record_xml(a, cfg):
    pub = a.get("publication") or {}
    vol, _, no = str(pub.get("issue") or "").partition("-")
    doi = article_doi(a, cfg)
    url = cfg["base_url"].rstrip("/") + f"/articles/{a['id']}/"
    authors = "".join(_el("author", x["name"]) for x in a.get("authors", []))
    keywords = "".join(_el("keyword", k) for k in a.get("keywords") or [])
    lang = (a.get("language") or "en").upper()
    return ("<record>"
            + _el("doi", doi) + _el("title", a.get("title", a["id"]))
            + f"<authors>{authors}</authors>"
            + _el("abstract", a.get("abstract")) + f"<keywords>{keywords}</keywords>"
            + _el("language", lang) + _el("journalTitle", cfg.get("title"))
            + _el("issn", cfg.get("issn_online")) + _el("volume", vol) + _el("issue", no)
            + _el("startPage", pub.get("article_number") or "") + _el("publicationDate", pub.get("published"))
            + _el("fulltextUrl", url) + _el("license", cfg.get("licence") or "CC-BY-4.0")
            + _el("publisher", cfg.get("publisher")) + "</record>")


def doaj_xml(slug, articles, cfg):
    body = "".join(record_xml(a, cfg) for a in articles)
    return f'<?xml version="1.0" encoding="UTF-8"?>\n<records issue="{escape(slug)}">{body}</records>\n'


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("slug")
    ap.add_argument("--out", default=str(ROOT / "_deposits"))
    a = ap.parse_args(argv)
    cfg = load_yaml(ROOT / "config/journal.yml", {})
    cfg.setdefault("base_url", "/")
    if not (ROOT / "issues" / f"{a.slug}.yml").exists():
        print(f"no issue record for {a.slug}", file=sys.stderr)
        return 2
    articles = issue_articles(a.slug)
    out = Path(a.out) / f"doaj-{a.slug}.xml"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(doaj_xml(a.slug, articles, cfg), encoding="utf-8")
    print(f"wrote {out} ({len(articles)} article(s))")
    return 0


if __name__ == "__main__":
    sys.exit(main())
