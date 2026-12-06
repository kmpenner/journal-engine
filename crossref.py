#!/usr/bin/env python3
"""Crossref deposit XML (schema 5.3.1) for one issue and its published articles (SPEC §10.1, M7).

Usage:
  python crossref.py 1-1                         # write _deposits/crossref-1-1.xml (no network)
  python crossref.py 1-1 --out DIR               # write to DIR
  python crossref.py 1-1 --deposit               # also POST to the Crossref deposit API

Deposit happens only with --deposit AND the environment variables CROSSREF_LOGIN_ID and
CROSSREF_LOGIN_PASSWORD (Actions secrets). Without them the script refuses and writes nothing remote.
An article gets a DOI only when config/journal.yml sets doi_prefix (pattern 10.xxxx/<abbrev>.<year>.<seq>),
or when the article record already has a doi; articles without a DOI are left out of the deposit.
"""
import argparse
import datetime
import os
import sys
import urllib.request
import uuid
from pathlib import Path
from xml.sax.saxutils import escape

from records import ROOT, abbr, all_submission_ids, load_meta, load_yaml

DEPOSIT_URL = "https://doi.crossref.org/servlet/deposit"
NS = "http://www.crossref.org/schema/5.3.1"


def issue_articles(slug, root=ROOT):
    """Published articles whose publication.issue is the given slug, in submission-id order."""
    out = []
    for sid in all_submission_ids(root):
        meta = load_meta(sid, root)
        if meta.get("status") == "published" and (meta.get("publication") or {}).get("issue") == slug:
            out.append(meta)
    return out


def article_doi(meta, cfg):
    if meta.get("doi"):
        return meta["doi"]
    prefix = cfg.get("doi_prefix")
    year = str((meta.get("publication") or {}).get("published") or "")[:4]
    if not prefix or not year:
        return None
    seq = meta["id"].split("-")[-1].lstrip("0") or "0"
    return f"{prefix}/{abbr(cfg)}.{year}.{seq}"


def split_name(name):
    parts = name.strip().split()
    if len(parts) == 1:
        return "", parts[0]
    return " ".join(parts[:-1]), parts[-1]


def _person(author, role="author", sequence="first"):
    given, sur = split_name(author["name"])
    orcid = author.get("orcid")
    o = f'<ORCID authenticated="false">https://orcid.org/{orcid}</ORCID>' if orcid else ""
    g = f"<given_name>{escape(given)}</given_name>" if given else ""
    return (f'<person_name contributor_role="{role}" sequence="{sequence}">{g}'
            f"<surname>{escape(sur)}</surname>{o}</person_name>")


def _date(iso, tag="publication_date"):
    parts = str(iso).split("-")
    if len(parts) != 3:
        return ""
    y, m, d = parts
    return f'<{tag} media_type="online"><month>{int(m)}</month><day>{int(d)}</day><year>{int(y)}</year></{tag}>'


def deposit_xml(slug, articles, cfg, batch_id=None, when=None):
    """Return the deposit XML for an issue. Articles without a DOI are skipped."""
    when = when or datetime.datetime.now(datetime.timezone.utc)
    batch_id = batch_id or f"{abbr(cfg)}-{slug}-{when.strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:8]}"
    contact = cfg.get("contact") or "unknown@example.org"
    vol, _, no = slug.partition("-")
    journal = cfg.get("title", "")
    issn = cfg.get("issn_online")
    parts = []
    for a in articles:
        doi = article_doi(a, cfg)
        if not doi:
            continue
        pub = a.get("publication") or {}
        authors = a.get("authors") or []
        people = "".join(_person(x, sequence="first" if i == 0 else "additional") for i, x in enumerate(authors))
        url = cfg["base_url"].rstrip("/") + f"/articles/{a['id']}/"
        pages = (f'<pages><first_page>{escape(str(pub["article_number"]))}</first_page></pages>'
                 if pub.get("article_number") else "")
        lang = a.get("language", "en")
        parts.append(
            f'<journal_article publication_type="full_text" language="{escape(lang)}">'
            f"<titles><title>{escape(a.get('title', a['id']))}</title></titles>"
            f"<contributors>{people}</contributors>"
            f"{_date(pub.get('published'))}{pages}"
            f'<doi_data><doi>{escape(doi)}</doi><resource>{escape(url)}</resource></doi_data>'
            f"</journal_article>")
    issue_block = (f"<journal_issue>{_date(pub_date_for(articles))}"
                   f'<issue>{escape(no)}</issue></journal_issue>') if parts else ""
    issn_xml = f'<issn media_type="electronic">{escape(issn)}</issn>' if issn else ""
    body = (f"<journal><journal_metadata><full_title>{escape(journal)}</full_title>"
            f"{issn_xml}</journal_metadata>{issue_block}{''.join(parts)}</journal>")
    head = (f"<head><doi_batch_id>{escape(batch_id)}</doi_batch_id>"
            f"<timestamp>{when.strftime('%Y%m%d%H%M%S')}</timestamp>"
            f"<depositor><depositor_name>{escape(cfg.get('publisher') or cfg.get('abbrev', ''))}</depositor_name>"
            f"<email_address>{escape(contact)}</email_address></depositor>"
            f"<registrant>{escape(cfg.get('publisher') or cfg.get('abbrev', ''))}</registrant></head>")
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            f'<doi_batch xmlns="{NS}" version="5.3.1" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" '
            f'xsi:schemaLocation="{NS} https://www.crossref.org/schemas/crossref5.3.1.xsd">'
            f"{head}<body>{body}</body></doi_batch>\n")


def pub_date_for(articles):
    dates = sorted(str((a.get("publication") or {}).get("published") or "") for a in articles)
    return dates[-1] if dates else "1970-01-01"


def multipart(fields, filename, payload):
    boundary = uuid.uuid4().hex
    chunks = []
    for k, v in fields.items():
        chunks.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    chunks.append(f'--{boundary}\r\nContent-Disposition: form-data; name="fname"; filename="{filename}"\r\n'
                  f"Content-Type: application/xml\r\n\r\n".encode() + payload + b"\r\n")
    chunks.append(f"--{boundary}--\r\n".encode())
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"


def deposit(xml_text, filename, env=None, opener=urllib.request.urlopen):
    """POST the deposit. Refuses unless both credentials are set in the environment."""
    env = os.environ if env is None else env
    login, pw = env.get("CROSSREF_LOGIN_ID"), env.get("CROSSREF_LOGIN_PASSWORD")
    if not login or not pw:
        raise RuntimeError("CROSSREF_LOGIN_ID and CROSSREF_LOGIN_PASSWORD must be set to deposit")
    body, ctype = multipart({"operation": "doMDUpload", "login_id": login, "login_passwd": pw},
                            filename, xml_text.encode("utf-8"))
    req = urllib.request.Request(DEPOSIT_URL, data=body, headers={"Content-Type": ctype}, method="POST")
    with opener(req, timeout=60) as r:  # noqa: S310 - fixed HTTPS endpoint
        return r.status, r.read().decode("utf-8", "replace")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("slug", help="issue slug, e.g. 1-1")
    ap.add_argument("--out", default=str(ROOT / "_deposits"))
    ap.add_argument("--deposit", action="store_true", help="POST to Crossref (needs CROSSREF_LOGIN_ID/PASSWORD)")
    a = ap.parse_args(argv)
    cfg = load_yaml(ROOT / "config/journal.yml", {})
    cfg.setdefault("base_url", "/")
    issue = ROOT / "issues" / f"{a.slug}.yml"
    if not issue.exists():
        print(f"no issue record at {issue}", file=sys.stderr)
        return 2
    articles = issue_articles(a.slug)
    xml = deposit_xml(a.slug, articles, cfg)
    out = Path(a.out) / f"crossref-{a.slug}.xml"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(xml, encoding="utf-8")
    print(f"wrote {out} ({len(articles)} article(s) in issue)")
    if a.deposit:
        if not (os.environ.get("CROSSREF_LOGIN_ID") and os.environ.get("CROSSREF_LOGIN_PASSWORD")):
            print("refusing to deposit: CROSSREF_LOGIN_ID and CROSSREF_LOGIN_PASSWORD are not set", file=sys.stderr)
            return 2
        status, text = deposit(xml, out.name)
        print(f"deposit HTTP {status}: {text[:200]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
