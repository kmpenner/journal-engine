"""Discovery and citation helpers for build.py (SPEC §8.3, §8.4, §10.3, §10.4). Pure functions, no I/O
except galleys(), which only lists files. Exports are generated from article records in build.py."""
import re
from pathlib import Path
from xml.sax.saxutils import escape

import scripture
from records import abbr

BOOK_NAME_BY_SLUG = {scripture.slug_of(name): name for name, _abbr, _ch in scripture.BOOKS}
GALLEY_FILES = ["article.html", "article.pdf", "article.jats.xml"]


def year_of(a):
    return str((a.get("publication") or {}).get("published") or "")[:4]


def kind_of(a):
    return "ai" if any(x.get("kind") == "ai" for x in a.get("authors", [])) else "human"


def search_record(a):
    """One MiniSearch document (SPEC §8.3). `folded` is the diacritic-free text for Hebrew and Greek."""
    text = a.get("_text", "")
    return {
        "id": a["id"], "title": a["_title"], "authors": [x["name"] for x in a.get("authors", [])],
        "abstract": a.get("abstract") or "", "keywords": a.get("keywords") or [],
        "section": a.get("section") or "", "year": year_of(a), "kind": kind_of(a),
        "books": a.get("_books", []), "text": text,
        "folded": scripture.fold(" ".join([a["_title"], a.get("abstract") or "", text])),
        "url": f"articles/{a['id']}/",
    }


def passage_index(articles):
    """{book slug: {'name', 'articles': [ids]}} for /passages/<slug>/ (SPEC §8.3)."""
    out = {}
    for a in articles:
        for slug in a.get("_books", []):
            entry = out.setdefault(slug, {"name": BOOK_NAME_BY_SLUG.get(slug, slug), "articles": []})
            if a["id"] not in entry["articles"]:
                entry["articles"].append(a["id"])
    return dict(sorted(out.items(), key=lambda kv: scripture.BOOK_BY_NAME.get(kv[1]["name"], {}).get("slug", kv[0])))


def bib_key(a, cfg=None):
    return abbr(cfg or {}) + a["id"].replace("-", "")


def _bib_escape(s):
    return str(s).replace("{", "\\{").replace("}", "\\}")


def bibtex(a, cfg):
    pub = a.get("publication") or {}
    vol, _, no = str(pub.get("issue") or "").partition("-")
    fields = {
        "author": " and ".join(x["name"] for x in a.get("authors", [])),
        "title": "{" + _bib_escape(a["_title"]) + "}",
        "journal": cfg["title"], "year": year_of(a), "volume": vol or None, "number": no or None,
        "pages": pub.get("article_number") or pub.get("pages"), "doi": a.get("doi"),
        "url": None if a.get("doi") else a["_citation"]["url"], "abstract": a.get("abstract"),
        "keywords": ", ".join(a.get("keywords") or []) or None,
    }
    body = ",\n".join(f"  {k} = {{{_bib_escape(v)}}}" for k, v in fields.items() if v)
    return f"@article{{{bib_key(a, cfg)},\n{body}\n}}\n"


def ris(a, cfg):
    pub = a.get("publication") or {}
    lines = ["TY  - JOUR"]
    lines += [f"AU  - {x['name']}" for x in a.get("authors", [])]
    lines.append(f"TI  - {a['_title']}")
    lines.append(f"JO  - {cfg['title']}")
    lines.append(f"PY  - {year_of(a)}")
    if pub.get("published"):
        lines.append(f"DA  - {str(pub['published']).replace('-', '/')}")
    if pub.get("issue"):
        lines.append(f"IS  - {str(pub['issue']).split('-')[-1]}")
        lines.append(f"VL  - {str(pub['issue']).split('-')[0]}")
    if pub.get("article_number"):
        lines.append(f"SP  - {pub['article_number']}")
    if a.get("doi"):
        lines.append(f"DO  - {a['doi']}")
    lines.append(f"UR  - {a['_citation']['url']}")
    for k in a.get("keywords") or []:
        lines.append(f"KW  - {k}")
    if a.get("abstract"):
        lines.append(f"AB  - {' '.join(str(a['abstract']).split())}")
    lines.append("ER  - ")
    return "\n".join(lines) + "\n"


def csl_json(articles, cfg):
    out = []
    for a in articles:
        pub = a.get("publication") or {}
        d = str(pub.get("published") or "")
        parts = [int(p) for p in d.split("-") if p.isdigit()]
        item = {"id": a["id"], "type": "article-journal", "title": a["_title"],
                "author": [{"literal": x["name"]} for x in a.get("authors", [])],
                "container-title": cfg["title"], "URL": a["_citation"]["url"], "language": a.get("language", "en")}
        if parts:
            item["issued"] = {"date-parts": [parts]}
        if a.get("doi"):
            item["DOI"] = a["doi"]
        if a.get("abstract"):
            item["abstract"] = a["abstract"]
        if pub.get("issue"):
            item["volume"], item["issue"] = str(pub["issue"]).split("-")[0], str(pub["issue"]).split("-")[-1]
        out.append(item)
    return out


def citation(a, cfg):
    """The journal's citation format (config `citation.default`): notes (SBL-like) or author-date."""
    if (cfg.get("citation") or {}).get("default") == "author-date":
        return author_date_citation(a, cfg)
    return sbl_citation(a, cfg)


def author_date_citation(a, cfg):
    """Chicago author-date journal citation: Author. Year. "Title." *Journal* vol: article number."""
    pub = a.get("publication") or {}
    names = [x["name"] for x in a.get("authors", [])]
    author = names[0] if len(names) == 1 else (", ".join(names[:-1]) + ", and " + names[-1] if len(names) > 1 else "")
    vol = str(pub.get("issue") or "").split("-")[0]
    tail = f" {vol}" if vol else ""
    if pub.get("article_number"):
        tail += f": {pub['article_number']}"
    year = f" {year_of(a)}." if year_of(a) else ""
    return f"{author}.{year} “{a['_title']}.” *{cfg['title']}*{tail}."


def sbl_citation(a, cfg):
    """SBL-style journal citation: Author. "Title." *Journal* vol (year) article number."""
    pub = a.get("publication") or {}
    names = [x["name"] for x in a.get("authors", [])]
    author = names[0] if len(names) == 1 else (", ".join(names[:-1]) + " and " + names[-1] if len(names) > 1 else "")
    vol = str(pub.get("issue") or "").split("-")[0]
    tail = f" {vol}" if vol else ""
    tail += f" ({year_of(a)})" if year_of(a) else ""
    if pub.get("article_number"):
        tail += f": {pub['article_number']}"
    return f"{author}. “{a['_title']}.” *{cfg['title']}*{tail}."


def galleys(production_root, sid):
    """Galley files present for an article: {filename: Path} for the current version, plus
    {'v2': {...}} style entries for correction versions (SPEC §8.4). Lists files only."""
    base = Path(production_root) / sid
    current = {f: base / f for f in GALLEY_FILES if (base / f).exists()}
    versions = {}
    for d in sorted(base.glob("v[0-9]*")) if base.exists() else []:
        if d.is_dir():
            versions[d.name] = {f: d / f for f in GALLEY_FILES if (d / f).exists()}
    return {"current": current, "versions": versions}


def oai_dc_record(a, cfg):
    """One oai_dc metadata element (Dublin Core), used in the static OAI repository (SPEC §10.3)."""
    rec = [("title", a["_title"])] + [("creator", x["name"]) for x in a.get("authors", [])]
    rec += [("description", a.get("abstract") or ""), ("date", str((a.get("publication") or {}).get("published") or "")),
            ("type", "Text"), ("language", a.get("language", "en")), ("publisher", cfg.get("publisher") or ""),
            ("identifier", a["_citation"]["url"]), ("rights", cfg.get("licence") or "")]
    if a.get("doi"):
        rec.append(("identifier", "doi:" + a["doi"]))
    rec += [("subject", k) for k in a.get("keywords") or []]
    body = "".join(f"<dc:{k}>{escape(str(v))}</dc:{k}>" for k, v in rec if v)
    return (f'<record><header><identifier>oai:{abbr(cfg)}:{escape(a["id"])}</identifier>'
            f'<datestamp>{escape(str((a.get("publication") or {}).get("published") or ""))}</datestamp></header>'
            f'<metadata><oai_dc:dc xmlns:oai_dc="http://www.openarchives.org/OAI/2.0/oai_dc/" '
            f'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" '
            f'xsi:schemaLocation="http://www.openarchives.org/OAI/2.0/oai_dc/ http://www.openarchives.org/OAI/2.0/oai_dc.xsd">'
            f'{body}</oai_dc:dc></metadata></record>')


def oai_static(articles, cfg, base):
    """The OAI-PMH static repository file and the precomputed responses (SPEC §10.3)."""
    name = escape(cfg["title"])
    identify = (f'<?xml version="1.0" encoding="UTF-8"?>\n<OAI-PMH xmlns="http://www.openarchives.org/OAI/2.0/">'
                f'<responseDate>now</responseDate><request verb="Identify">{escape(base)}oai/static.xml</request>'
                f'<Identify><repositoryName>{name}</repositoryName><baseURL>{escape(base)}oai/static.xml</baseURL>'
                f'<protocolVersion>2.0</protocolVersion><adminEmail>{escape(cfg.get("contact") or "")}</adminEmail>'
                f'<earliestDatestamp>0000-01-01</earliestDatestamp><deletedRecord>no</deletedRecord>'
                f'<granularity>YYYY-MM-DD</granularity></Identify></OAI-PMH>\n')
    formats = ('<?xml version="1.0" encoding="UTF-8"?>\n<OAI-PMH xmlns="http://www.openarchives.org/OAI/2.0/">'
               '<responseDate>now</responseDate><request verb="ListMetadataFormats">' + escape(base) + 'oai/static.xml</request>'
               '<ListMetadataFormats><metadataFormat><metadataPrefix>oai_dc</metadataPrefix>'
               '<schema>http://www.openarchives.org/OAI/2.0/oai_dc.xsd</schema>'
               '<metadataNamespace>http://www.openarchives.org/OAI/2.0/oai_dc/</metadataNamespace>'
               '</metadataFormat></ListMetadataFormats></OAI-PMH>\n')
    records = "".join(oai_dc_record(a, cfg) for a in articles)
    listing = ('<?xml version="1.0" encoding="UTF-8"?>\n<OAI-PMH xmlns="http://www.openarchives.org/OAI/2.0/">'
               f'<responseDate>now</responseDate><request verb="ListRecords" metadataPrefix="oai_dc">{escape(base)}oai/static.xml</request>'
               f'<ListRecords>{records}</ListRecords></OAI-PMH>\n')
    return {"Identify.xml": identify, "ListMetadataFormats.xml": formats,
            "ListRecords-oai_dc.xml": listing, "static.xml": listing}


def robots(base):
    return f"User-agent: *\nAllow: /\nSitemap: {base}sitemap.xml\n"
