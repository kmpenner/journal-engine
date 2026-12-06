#!/usr/bin/env python3
"""DOIs and preservation through Zenodo (SPEC §10.1, §10.4). Run by archive.yml after /publish-issue.

Usage:
  python zenodo.py plan                 # list published articles that still need a DOI (no network)
  python zenodo.py deposit              # deposit them: needs ZENODO_TOKEN; ZENODO_SANDBOX=1 uses sandbox.zenodo.org
  python zenodo.py wayback              # ask the Internet Archive to snapshot every published article URL

Each article becomes one Zenodo record (upload type publication/article) carrying the PDF, JATS and HTML
galleys, CC BY 4.0, the abstract, keywords, creators with ORCID iDs and the journal volume and issue.
Zenodo registers a DataCite DOI (10.5281/zenodo.N) and keeps a preservation copy at CERN.
The DOI and record id are written back to submissions/<id>/meta.yml as doi and zenodo. An article that
already has a doi (from Zenodo or a later Crossref prefix) is left alone, so reruns are safe.
"""
import argparse
import json
import os
import sys
import urllib.parse
import urllib.request
from pathlib import Path

from records import ROOT, bot_name, add_history, all_submission_ids, load_meta, load_yaml, save_meta

LIVE = "https://zenodo.org/api"
SANDBOX = "https://sandbox.zenodo.org/api"
GALLEYS = ("article.pdf", "article.jats.xml", "article.html")


def pending(root=ROOT):
    """Published, unretracted articles with no DOI yet, in id order."""
    out = []
    for sid in all_submission_ids(root):
        meta = load_meta(sid, root)
        if meta.get("status") == "published" and not meta.get("doi") and not meta.get("retracted"):
            out.append(meta)
    return out


def article_url(meta, cfg):
    return f"{cfg.get('base_url', '/').rstrip('/')}/articles/{meta['id']}/"


def creator(author):
    name = author["name"].strip()
    parts = name.split()
    c = {"name": f"{parts[-1]}, {' '.join(parts[:-1])}" if len(parts) > 1 and author.get("kind") != "ai" else name}
    if author.get("orcid"):
        c["orcid"] = author["orcid"]
    if author.get("affiliation"):
        c["affiliation"] = author["affiliation"]
    elif author.get("kind") == "ai":
        c["affiliation"] = f"AI model{': ' + author['model'] if author.get('model') else ''}"
    return c


def metadata(meta, cfg):
    pub = meta.get("publication") or {}
    vol, _, no = (pub.get("issue") or "").partition("-")
    m = {
        "upload_type": "publication",
        "publication_type": "article",
        "title": meta.get("title") or meta.get("_title"),
        "creators": [creator(a) for a in meta.get("authors", [])],
        "description": meta.get("abstract") or meta.get("title"),
        "access_right": "open",
        "license": "cc-by-4.0",
        "keywords": list(meta.get("keywords") or []),
        "language": {"en": "eng", "de": "deu", "fr": "fra", "he": "heb", "es": "spa"}.get(meta.get("language", "en"), "eng"),
        "journal_title": cfg.get("title"),
        "journal_volume": vol or None,
        "journal_issue": no or None,
        "journal_pages": pub.get("article_number") or pub.get("pages"),
        "publication_date": pub.get("published"),
        "related_identifiers": [{"identifier": article_url(meta, cfg), "relation": "isAlternateIdentifier",
                                 "resource_type": "publication-article"}],
        "notes": meta.get("ai_disclosure") and f"AI disclosure: {meta['ai_disclosure']}",
    }
    if cfg.get("zenodo_community"):
        m["communities"] = [{"identifier": cfg["zenodo_community"]}]
    return {k: v for k, v in m.items() if v not in (None, "", [])}


class Client:
    def __init__(self, token, sandbox=False, opener=urllib.request.urlopen):
        self.base, self.token, self.opener = (SANDBOX if sandbox else LIVE), token, opener

    def call(self, method, url, body=None, ctype="application/json"):
        if not url.startswith("http"):
            url = self.base + url
        data = json.dumps(body).encode() if ctype == "application/json" and body is not None else body
        req = urllib.request.Request(url, data=data, method=method,
                                     headers={"Authorization": f"Bearer {self.token}", "Content-Type": ctype})
        with self.opener(req, timeout=120) as resp:
            raw = resp.read()
        return json.loads(raw) if raw else {}

    def deposit(self, meta, cfg, pdir):
        dep = self.call("POST", "/deposit/depositions", {})
        bucket = dep["links"]["bucket"]
        for name in GALLEYS:
            f = pdir / name
            if f.exists():
                self.call("PUT", f"{bucket}/{urllib.parse.quote(meta['id'] + '-' + name)}", f.read_bytes(),
                          ctype="application/octet-stream")
        self.call("PUT", f"/deposit/depositions/{dep['id']}", {"metadata": metadata(meta, cfg)})
        done = self.call("POST", f"/deposit/depositions/{dep['id']}/actions/publish")
        return done["doi"], done.get("record_id") or done["id"]


def deposit_all(root=ROOT, env=None, opener=urllib.request.urlopen):
    env = os.environ if env is None else env
    token = env.get("ZENODO_TOKEN")
    if not token:
        raise SystemExit("ZENODO_TOKEN is not set; refusing to deposit")
    sandbox = env.get("ZENODO_SANDBOX") == "1"
    client = Client(token, sandbox, opener)
    cfg = load_yaml(root / "config/journal.yml", {})
    done = []
    for meta in pending(root):
        pdir = root / "production" / meta["id"]
        doi, rec = client.deposit(meta, cfg, pdir)
        meta["doi"] = doi
        meta["zenodo"] = {"record": rec, "sandbox": sandbox}
        add_history(meta, f"DOI {doi} registered through Zenodo", bot_name(cfg))
        save_meta(meta["id"], meta, root)
        done.append({"id": meta["id"], "doi": doi})
    return done


def wayback(root=ROOT, opener=urllib.request.urlopen):
    cfg = load_yaml(root / "config/journal.yml", {})
    out = []
    for sid in all_submission_ids(root):
        meta = load_meta(sid, root)
        if meta.get("status") != "published":
            continue
        url = article_url(meta, cfg)
        try:
            with opener(urllib.request.Request("https://web.archive.org/save/" + url, method="GET"), timeout=120) as r:
                out.append({"url": url, "status": r.status})
        except Exception as e:  # a failed snapshot must not fail publication
            out.append({"url": url, "error": str(e)[:200]})
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["plan", "deposit", "wayback"])
    ap.add_argument("--root", default=str(ROOT))
    a = ap.parse_args(argv)
    root = Path(a.root)
    if a.cmd == "plan":
        result = [m["id"] for m in pending(root)]
    elif a.cmd == "deposit":
        result = deposit_all(root)
    else:
        result = wayback(root)
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
