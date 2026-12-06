#!/usr/bin/env python3
"""Build the static site into _site/ (SPEC §8).

Usage:
  python3 build.py                 # build from submissions/ and reviews/ (published articles only)
  python3 build.py --sample        # also include examples/ (fictional SAMPLE article, for template testing)
  python3 build.py --out DIR       # write to DIR instead of _site/

Needs Python 3, Jinja2, PyYAML and the markdown package (see requirements.txt). Only articles with
status "published" are rendered, so drafts, rejected and in-review work never reach the public site.
"""
import argparse
import datetime
import html
import json
import re
import shutil
import sys
from pathlib import Path

import markdown
from jinja2 import Environment, FileSystemLoader, select_autoescape

import discovery
import scripture
from jinja2 import ChoiceLoader

from records import ENGINE, ROOT, feature, load_yaml

RTL_LANGS = {"he", "arc", "syr", "yi", "ar", "fa"}
SAMPLE_ROOT = ROOT / "examples"
SECTION_TITLES = {"articles": "Articles", "notes": "Notes", "reviews": "Book Reviews"}


def pandoc_spans(text):
    """[text]{lang=he} -> <span lang="he" dir="rtl">text</span> (SPEC §8.5)."""
    def repl(m):
        lang = m.group(2)
        d = "rtl" if lang.split("-")[0] in RTL_LANGS else "ltr"
        return f'<span lang="{lang}" dir="{d}">{m.group(1)}</span>'
    return re.sub(r"\[([^\]\n]+)\]\{lang=([A-Za-z-]+)\}", repl, text)


def render_md(text):
    text = pandoc_spans(text)
    return markdown.markdown(text, extensions=["tables", "footnotes", "fenced_code"])


def strip_first_heading(text):
    lines = text.splitlines()
    if lines and lines[0].startswith("# "):
        return "\n".join(lines[1:]).lstrip("\n")
    return text


def plain_text(text):
    text = re.sub(r"<[^>]+>", " ", render_md(text))
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def load_policies(root):
    out = []
    for p in sorted((root / "config/policies").glob("*.md")):
        title = next((l.lstrip("# ").strip() for l in p.read_text().splitlines() if l.startswith("# ")), p.stem)
        out.append({"slug": p.stem, "title": title, "html": render_md(strip_first_heading(p.read_text()))})
    return out


def load_articles(root, include_sample):
    roots = [(root / "submissions", root / "reviews")]
    if include_sample:
        roots.append((SAMPLE_ROOT / "submissions", SAMPLE_ROOT / "reviews"))
    articles = []
    for subs, revs in roots:
        if not subs.exists():
            continue
        for sdir in sorted(subs.iterdir()):
            meta = load_yaml(sdir / "meta.yml")
            if not meta or meta.get("status") != "published":
                continue
            if meta.get("sample") and not include_sample:
                continue
            sid = meta["id"]
            manuscript = (sdir / "manuscript.md").read_text() if (sdir / "manuscript.md").exists() else ""
            rounds = []
            for rdir in sorted((revs / sid).glob("round-*"), key=lambda p: int(p.name.split("-")[1])) \
                    if (revs / sid).exists() else []:
                reports = [load_yaml(p) for p in sorted(rdir.glob("*.json")) if p.name != "decision.json"]
                decision = load_yaml(rdir / "decision.json", {}) if (rdir / "decision.json").exists() else {}
                letter = (rdir / "letter.md").read_text() if (rdir / "letter.md").exists() else ""
                rounds.append({"round": int(rdir.name.split("-")[1]), "reports": reports,
                               "decision": decision, "letter": letter})
            meta["_manuscript_html"] = render_md(strip_first_heading(manuscript))
            meta["_text"] = plain_text(manuscript)
            meta["_books"] = scripture.books_in(manuscript) if SCRIPTURE else []
            meta["_rounds"] = rounds
            meta["_title"] = meta.get("title", sid)
            meta["_sample"] = bool(meta.get("sample"))
            articles.append(meta)
    articles.sort(key=lambda m: (m.get("publication") or {}).get("published") or "", reverse=True)
    return articles


def load_issues(root):
    out = []
    for p in sorted((root / "issues").glob("*.yml")) if (root / "issues").exists() else []:
        data = load_yaml(p)
        if data:
            data["_slug"] = f"{data['volume']}-{data['number']}"
            out.append(data)
    return sorted(out, key=lambda i: (i["volume"], i["number"]), reverse=True)


def copy_galleys(files, dest):
    dest.mkdir(parents=True, exist_ok=True)
    for name, src in files.items():
        shutil.copy(src, dest / name)


def write_page(out_dir, rel, env, cfg, title, body_html, depth, lead=None):
    path = out_dir.joinpath(*rel.split("/"))
    path.mkdir(parents=True, exist_ok=True)
    html_text = env.get_template("page.html").render(cfg=cfg, root="../" * depth, sample_build=False,
                                                     title=title, body_html=body_html, lead=lead)
    (path / "index.html").write_text(html_text, encoding="utf-8")


def article_url(base, sid):
    return f"{base}articles/{sid}/"


def authors_line(meta):
    return "; ".join(a["name"] + (" (AI)" if a.get("kind") == "ai" else "") for a in meta.get("authors", []))


def citation_meta(meta, cfg):
    """Highwire citation_*, Dublin Core, JSON-LD and Open Graph tags (SPEC §8.2)."""
    pub = meta.get("publication") or {}
    date = str(pub.get("published") or "")
    url = article_url(cfg["base_url"], meta["id"])
    authors = [a["name"] for a in meta.get("authors", [])]
    ld = {
        "@context": "https://schema.org", "@type": "ScholarlyArticle",
        "headline": meta["_title"], "name": meta["_title"],
        "author": [{"@type": "Person", "name": a} for a in authors],
        "datePublished": date, "inLanguage": meta.get("language", "en"),
        "description": meta.get("abstract", ""), "keywords": meta.get("keywords", []),
        "isPartOf": {"@type": "Periodical", "name": cfg["title"], "issn": cfg.get("issn_online")},
        "license": cfg.get("licence_url"), "url": url, "identifier": meta.get("doi"),
    }
    return {
        "citation_title": meta["_title"],
        "citation_authors": authors,
        "citation_publication_date": date.replace("-", "/"),
        "citation_journal_title": cfg["title"],
        "citation_issn": cfg.get("issn_online"),
        "citation_volume": (pub.get("issue") or "").split("-")[0] or None,
        "citation_issue": (pub.get("issue") or "").split("-")[-1] or None,
        "citation_firstpage": pub.get("article_number") or pub.get("pages"),
        "citation_doi": meta.get("doi"),
        "citation_pdf_url": None,
        "citation_abstract_html_url": url,
        "citation_keywords": meta.get("keywords", []),
        "citation_language": meta.get("language", "en"),
        "dc": {"DC.title": meta["_title"], "DC.creator": authors, "DC.date": date,
               "DC.description": meta.get("abstract", ""), "DC.language": meta.get("language", "en"),
               "DC.rights": cfg.get("licence"), "DC.identifier": meta.get("doi") or url,
               "DC.publisher": cfg.get("publisher")},
        "jsonld": json.dumps(ld, ensure_ascii=False, indent=1),
        "url": url,
    }


SCRIPTURE = False


def build(out_dir, include_sample=False):
    global SCRIPTURE
    cfg = load_yaml(ROOT / "config/journal.yml", {})
    SCRIPTURE = feature("scripture", cfg=cfg)
    cfg["_scripture"] = SCRIPTURE
    cfg.setdefault("citation", {}).setdefault("label", "SBL")
    cfg.setdefault("base_url", "/")
    if not cfg["base_url"].endswith("/"):
        cfg["base_url"] += "/"
    roles = load_yaml(ROOT / "config/roles.yml", {})
    sections = load_yaml(ROOT / "config/sections.yml", [])
    policies = load_policies(ROOT)
    articles = load_articles(ROOT, include_sample)
    issues = load_issues(ROOT)
    for a in articles:
        a["_sec"] = SECTION_TITLES.get(a.get("section"), a.get("section"))
    # A journal may override any template in its own templates/ folder.
    env = Environment(loader=ChoiceLoader([FileSystemLoader(str(ROOT / "templates")),
                                           FileSystemLoader(str(ENGINE / "templates"))]),
                      autoescape=select_autoescape(["html", "xml"]), trim_blocks=True, lstrip_blocks=True)
    env.globals["authors_line"] = authors_line

    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)
    (out_dir / ".nojekyll").write_text("")
    shutil.copytree(ENGINE / "static", out_dir / "static")
    if (ROOT / "static").is_dir():
        shutil.copytree(ROOT / "static", out_dir / "static", dirs_exist_ok=True)

    def write(rel, template, depth, **ctx):
        base = {"cfg": cfg, "root": "../" * depth, "sample_build": include_sample}
        base.update(ctx)
        path = out_dir.joinpath(*rel.split("/")) if rel else out_dir
        path.mkdir(parents=True, exist_ok=True)
        (path / "index.html").write_text(env.get_template(template).render(**base), encoding="utf-8")

    latest_issue = next((i for i in issues if i.get("status") == "published"), None)
    write("", "index.html", 0, articles=articles[:10], issue=latest_issue, policies=policies)
    write("about", "page.html", 1, title="About", body_html=render_md(
        cfg.get("about") or f"The {cfg.get('title', 'journal')} publishes critical scholarship in "
        f"{cfg.get('field', 'its field')}. Its scope, author guidelines and policies are linked below."
        "\n\n"
        + "\n".join(f"- [{p['title']}](../about/policies/{p['slug']}/)" for p in policies)), lead=None)
    for p in policies:
        write(f"about/policies/{p['slug']}", "page.html", 3, title=p["title"], body_html=p["html"], lead=None)
    names = roles.get("names") or {}
    team = [{"login": u, "name": names.get(u, u)} for u in roles.get("editors", [])]
    team_sections = [{"user": s.get("user"), "sections": s.get("sections", [])}
                     for s in roles.get("section_editors", []) or []]
    write("about/editorial-team", "team.html", 2, editors=team, section_editors=team_sections,
          reviewers=roles.get("reviewers", []) or [])
    submit_html = render_md(
        "1. Create an ORCID iD if you do not have one.\n"
        "2. Read the [focus and scope](../about/policies/focus-scope/) and the "
        "[author guidelines](../about/policies/author-guidelines/).\n"
        "3. Submit using the button below. Submissions go through an editorial triage before any review.\n")
    write("submit", "page.html", 1, title="Submit", body_html=submit_html, lead="Submit a manuscript",
          submit_url=cfg.get("submit_url"))
    write("issues", "issues.html", 1, issues=issues)
    for i in issues:
        ia = [a for a in articles if (a.get("publication") or {}).get("issue") == i["_slug"]]
        write(f"issues/{i['_slug']}", "issue.html", 2, issue=i, articles=ia, sections=sections,
              section_titles=SECTION_TITLES)

    production_root = ROOT / "production"
    for a in articles:
        a["_citation"] = citation_meta(a, cfg)
        a["_cite"] = discovery.citation(a, cfg)
        a["_galleys"] = discovery.galleys(production_root, a["id"])
        write(f"articles/{a['id']}", "article.html", 2, a=a, meta=a["_citation"])
        adir = out_dir / "articles" / a["id"]
        (adir / "article.bib").write_text(discovery.bibtex(a, cfg), encoding="utf-8")
        (adir / "article.ris").write_text(discovery.ris(a, cfg), encoding="utf-8")
        copy_galleys(a["_galleys"]["current"], adir)
        for ver, files in a["_galleys"]["versions"].items():
            copy_galleys(files, adir / ver)

    feed_items = articles[:50]
    today = datetime.date.today().isoformat()
    (out_dir / "feed.xml").write_text(env.get_template("feed.xml").render(cfg=cfg, articles=feed_items, base=cfg["base_url"]), encoding="utf-8")
    (out_dir / "atom.xml").write_text(env.get_template("atom.xml").render(cfg=cfg, articles=feed_items, base=cfg["base_url"], updated=today), encoding="utf-8")
    (out_dir / "robots.txt").write_text(discovery.robots(cfg["base_url"]), encoding="utf-8")

    # Search (SPEC §8.3): index plus the /search/ page with MiniSearch from jsDelivr.
    search_docs = [discovery.search_record(a) for a in articles]
    (out_dir / "search-index.json").write_text(json.dumps(search_docs, ensure_ascii=False), encoding="utf-8")
    write("search", "search.html", 1, title="Search")
    write("dashboard", "dashboard.html", 1, title="Editorial dashboard")

    # Passages (SPEC §8.3): one page per biblical book that articles discuss (features.scripture only).
    titles = {a["id"]: a["_title"] for a in articles}
    idx = discovery.passage_index(articles) if SCRIPTURE else {}
    rows = "".join(f'<li><a href="{slug}/">{html.escape(v["name"])}</a> ({len(v["articles"])})</li>'
                   for slug, v in idx.items())
    if SCRIPTURE:
        write_page(out_dir, "passages", env, cfg, "Browse by passage",
                   f"<ul>{rows}</ul>" if rows else "<p>No biblical passages are referred to yet.</p>", 1)
    for slug, v in idx.items():
        items = "".join(f'<li><a href="../../articles/{aid}/">{html.escape(titles[aid])}</a></li>' for aid in v["articles"])
        write_page(out_dir, f"passages/{slug}", env, cfg, v["name"], f"<ul>{items}</ul>", 2,
                   lead=f"Articles that discuss {v['name']}.")

    # Exports (SPEC §10.4): whole-journal BibTeX, RIS and CSL-JSON, plus the API.
    export_dir = out_dir / "export"
    export_dir.mkdir()
    (export_dir / "articles.bib").write_text("\n".join(discovery.bibtex(a, cfg) for a in articles), encoding="utf-8")
    (export_dir / "articles.ris").write_text("\n".join(discovery.ris(a, cfg) for a in articles), encoding="utf-8")
    (export_dir / "articles.csl.json").write_text(json.dumps(discovery.csl_json(articles, cfg), indent=2, ensure_ascii=False),
                                                 encoding="utf-8")
    write_page(out_dir, "export", env, cfg, "Export",
               "<ul><li><a href=\"articles.bib\">BibTeX</a></li><li><a href=\"articles.ris\">RIS</a></li>"
               "<li><a href=\"articles.csl.json\">CSL-JSON</a></li></ul>", 1)

    # OAI-PMH static repository (SPEC §10.3).
    oai_dir = out_dir / "oai"
    oai_dir.mkdir()
    for name, text in discovery.oai_static(articles, cfg, cfg["base_url"]).items():
        (oai_dir / name).write_text(text, encoding="utf-8")

    urls = [cfg["base_url"]] + [cfg["base_url"] + p for p in
            ["about/", "about/editorial-team/", "submit/", "issues/", "search/", "passages/", "export/"]] + \
           [cfg["base_url"] + f"about/policies/{p['slug']}/" for p in policies] + \
           [cfg["base_url"] + f"issues/{i['_slug']}/" for i in issues] + \
           [article_url(cfg["base_url"], a["id"]) for a in articles] + \
           [cfg["base_url"] + f"passages/{slug}/" for slug in discovery.passage_index(articles)]
    (out_dir / "sitemap.xml").write_text(env.get_template("sitemap.xml").render(urls=urls, lastmod=today), encoding="utf-8")
    api_dir = out_dir / "api"
    api_dir.mkdir()
    (api_dir / "issues.json").write_text(json.dumps(
        [{k: v for k, v in i.items() if not k.startswith("_")} | {"slug": i["_slug"]} for i in issues],
        indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    api = [{"id": a["id"], "title": a["_title"], "authors": [x["name"] for x in a.get("authors", [])],
            "ai_authored": any(x.get("kind") == "ai" for x in a.get("authors", [])),
            "section": a.get("section"), "keywords": a.get("keywords", []), "abstract": a.get("abstract"),
            "published": (a.get("publication") or {}).get("published"), "doi": a.get("doi"),
            "licence": a.get("licence", cfg.get("licence")), "url": a["_citation"]["url"],
            "sample": a["_sample"]} for a in articles]
    (api_dir / "articles.json").write_text(json.dumps({"journal": cfg["title"], "articles": api}, indent=2, ensure_ascii=False),
                                           encoding="utf-8")
    return {"articles": len(articles), "issues": len(issues), "pages": sum(1 for _ in out_dir.rglob("index.html"))}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sample", action="store_true", help="include the fictional SAMPLE article from examples/")
    ap.add_argument("--out", default=str(ROOT / "_site"), help="output directory (default _site/)")
    args = ap.parse_args(argv)
    stats = build(Path(args.out), include_sample=args.sample)
    print(f"built {args.out}: {stats['articles']} article(s), {stats['issues']} issue(s), {stats['pages']} page(s)"
          + (" [SAMPLE INCLUDED]" if args.sample else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
