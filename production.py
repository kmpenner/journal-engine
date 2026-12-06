#!/usr/bin/env python3
"""Production galleys for one article (SPEC §7). Run by production.yml after /build-galleys.

Usage:
  production.py build <id> [--root DIR]

Reads production/<id>/article.md (copyedited) and writes into production/<id>/:
  article.html     HTML fragment (Pandoc, or the Python markdown package when Pandoc is absent)
  article.pdf      LuaLaTeX via Pandoc, skipped when lualatex is absent
  article.jats.xml JATS 1.3 publishing tag set via Pandoc `-t jats_publishing`
Pandoc always runs with --sandbox, so a manuscript cannot read or write arbitrary files.
Citations: if production/<id>/references.json (CSL-JSON) or references.bib exists, Pandoc --citeproc
renders it in SBL style (csl/, SBL Handbook 2nd ed.): notes by default, author-date when the
submission's meta.yml sets citation_style: author-date.
Biblical languages: latex/biblical-languages.lua detects Hebrew/Syriac script (and honours [..]{lang=he} spans), setting it right to left; the PDF uses
the vendored Gentium Book Plus and Ezra SIL fonts in fonts/ (preamble latex/header.tex.in).
Prints JSON: {"id", "produced": {kind: path}, "skipped": {kind: reason}}. Exit 0, or 2 when no article.md.
"""
import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

from records import ENGINE, ROOT, asset, journal_cfg, load_yaml

MAX_PANDOC_SECONDS = 120


# Citation styles per journal: config/journal.yml `citation: {csl: {notes: <file>, author-date: <file>},
# default: notes|author-date}`. A journal's own csl/ folder is searched before the engine's.
DEFAULT_CSL = {"notes": "society-of-biblical-literature-fullnote-bibliography.csl",
               "author-date": "society-of-biblical-literature-author-date.csl"}
FILTER = ENGINE / "latex" / "biblical-languages.lua"


def csl_files(cfg=None):
    cfg = cfg if cfg is not None else journal_cfg()
    return (cfg.get("citation") or {}).get("csl") or DEFAULT_CSL


def _pandoc_args(src, extra):
    return ["pandoc", "--sandbox", "--from", "markdown+smart", "--lua-filter", str(FILTER), *extra, str(src)]


def _run_pandoc(args, cwd):
    proc = subprocess.run(args, capture_output=True, text=True, cwd=cwd, timeout=MAX_PANDOC_SECONDS)
    if proc.returncode != 0:
        raise RuntimeError(f"pandoc failed: {proc.stderr.strip()[:300]}")
    return proc.stdout


def citation_style(pdir, cfg=None):
    """The submission's own choice if the journal offers it, else the journal's default."""
    cfg = cfg if cfg is not None else journal_cfg()
    offered = csl_files(cfg)
    meta = load_yaml(pdir.parent.parent / "submissions" / pdir.name / "meta.yml", {}) or {}
    if meta.get("citation_style") in offered:
        return meta["citation_style"]
    default = (cfg.get("citation") or {}).get("default", "notes")
    return default if default in offered else next(iter(offered))


def _citeproc_args(pdir):
    for name in ("references.json", "references.bib"):
        refs = pdir / name
        if refs.exists():
            csl = asset("csl/" + csl_files()[citation_style(pdir)])
            return ["--citeproc", "--bibliography", str(refs), "--csl", str(csl)]
    return []


def _pdf_header(pdir):
    tex = (ENGINE / "latex" / "header.tex.in").read_text().replace("@FONTS@", str((ENGINE / "fonts").resolve()))
    out = pdir / ".header.tex"
    out.write_text(tex, encoding="utf-8")
    return out


def build_html(src, pdir, have_pandoc):
    if have_pandoc:
        out = _run_pandoc(_pandoc_args(src, ["--to", "html5", *_citeproc_args(pdir)]), pdir)
    else:
        import markdown  # already a dependency of build.py
        out = markdown.markdown(src.read_text(), extensions=["tables", "footnotes", "fenced_code"])
    (pdir / "article.html").write_text(out, encoding="utf-8")
    return pdir / "article.html"


def build_pdf(src, pdir):
    if shutil.which("lualatex") is None:
        return None, "lualatex not installed"
    out = pdir / "article.pdf"
    try:
        _run_pandoc(_pandoc_args(src, ["--to", "pdf", "--pdf-engine=lualatex", "--output", str(out),
                                       "--include-in-header", str(_pdf_header(pdir)),
                                       "-V", "geometry:a4paper,margin=2.5cm", "-V", "fontsize=11pt",
                                       "-V", "linkcolor=black", "-V", "urlcolor=black",
                                       *_citeproc_args(pdir)]), pdir)
    except RuntimeError as e:
        # A LaTeX or font problem must not lose the HTML and JATS galleys; the reason is reported instead.
        return None, str(e)
    return out, None


def build_jats(src, pdir):
    out = pdir / "article.jats.xml"
    xml = _run_pandoc(_pandoc_args(src, ["--to", "jats_publishing", "--standalone", *_citeproc_args(pdir)]), pdir)
    out.write_text(xml, encoding="utf-8")
    return out


def build(sid, root=ROOT):
    pdir = root / "production" / sid
    src = pdir / "article.md"
    if not src.exists():
        return {"id": sid, "produced": {}, "skipped": {"all": "production/<id>/article.md is missing"}}, 2
    have_pandoc = shutil.which("pandoc") is not None
    produced, skipped = {}, {}
    if not have_pandoc:
        skipped["pandoc"] = "pandoc not installed; HTML built with the markdown package, no PDF or JATS"
    produced["html"] = str(build_html(src, pdir, have_pandoc))
    if have_pandoc:
        pdf, why = build_pdf(src, pdir)
        if pdf:
            produced["pdf"] = str(pdf)
        else:
            skipped["pdf"] = why
        produced["jats"] = str(build_jats(src, pdir))
    return {"id": sid, "produced": produced, "skipped": skipped}, 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("build")
    p.add_argument("id")
    p.add_argument("--root", default=str(ROOT))
    a = ap.parse_args(argv)
    result, code = build(a.id, Path(a.root))
    print(json.dumps(result, indent=2))
    return code


if __name__ == "__main__":
    sys.exit(main())
