import shutil
import subprocess

import pytest

import production


@pytest.fixture
def article(tmp_path):
    pdir = tmp_path / "production/2026-0001"
    pdir.mkdir(parents=True)
    (pdir / "article.md").write_text("# Title\n\nSome *text* with a Hebrew word [בְּרֵאשִׁית]{lang=he}.\n")
    return tmp_path


def test_missing_article_exits_2(tmp_path):
    result, code = production.build("2026-0001", tmp_path)
    assert code == 2 and "missing" in result["skipped"]["all"]


def test_without_pandoc_html_only_and_no_subprocess(article, monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda name: None)
    calls = []
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: calls.append(a))
    result, code = production.build("2026-0001", article)
    assert code == 0 and calls == []
    assert "html" in result["produced"] and "pdf" not in result["produced"] and "jats" not in result["produced"]
    assert "pandoc" in result["skipped"]
    assert "<em>text</em>" in (article / "production/2026-0001/article.html").read_text()


def test_pandoc_is_always_sandboxed(article, monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/" + name)
    seen = []

    def fake_run(args, **kw):
        seen.append(args)
        return subprocess.CompletedProcess(args, 0, stdout="<x/>", stderr="")
    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setattr(production, "build_pdf", lambda src, pdir: (None, "lualatex not installed"))
    result, code = production.build("2026-0001", article)
    assert code == 0
    assert seen, "pandoc should have been called"
    assert all("--sandbox" in args for args in seen)
    jats_call = [a for a in seen if "jats_publishing" in a]
    assert jats_call and "--sandbox" in jats_call[0]
    assert "jats" in result["produced"]


def test_pdf_skipped_without_lualatex(article, monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda name: None if name == "lualatex" else "/bin/" + name)
    monkeypatch.setattr(subprocess, "run", lambda args, **k: subprocess.CompletedProcess(args, 0, stdout="<x/>", stderr=""))
    out, why = production.build_pdf(article / "production/2026-0001/article.md", article / "production/2026-0001")
    assert out is None and "lualatex" in why


def test_citeproc_only_with_references(article):
    pdir = article / "production/2026-0001"
    assert production._citeproc_args(pdir) == []
    (pdir / "references.json").write_text("[]")
    args = production._citeproc_args(pdir)
    assert "--citeproc" in args and "--bibliography" in args


@pytest.mark.skipif(shutil.which("pandoc") is None, reason="pandoc not installed")
def test_real_pandoc_html_and_jats(article):
    result, code = production.build("2026-0001", article)
    assert code == 0 and "html" in result["produced"] and "jats" in result["produced"]
    assert "jats-publishing" in (article / "production/2026-0001/article.jats.xml").read_text() or \
        "<article" in (article / "production/2026-0001/article.jats.xml").read_text()


def test_sbl_notes_csl_by_default_and_author_date_on_request(article):
    pdir = article / "production/2026-0001"
    (pdir / "references.json").write_text("[]")
    args = production._citeproc_args(pdir)
    assert args[-1].endswith("society-of-biblical-literature-fullnote-bibliography.csl")
    sub = pdir.parent.parent / "submissions" / pdir.name
    sub.mkdir(parents=True, exist_ok=True)
    (sub / "meta.yml").write_text("citation_style: author-date\n")
    assert production._citeproc_args(pdir)[-1].endswith("society-of-biblical-literature-author-date.csl")


def test_hebrew_span_is_rtl_in_html(article):
    if shutil.which("pandoc") is None:
        pytest.skip("pandoc not installed")
    pdir = article / "production/2026-0001"
    production.build_html(pdir / "article.md", pdir, True)
    assert 'dir="rtl"' in (pdir / "article.html").read_text()
