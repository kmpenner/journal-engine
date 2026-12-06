import discovery

CFG = {"abbrev": "JDBS", "title": "Journal of Digital Biblical Studies", "licence": "CC-BY-4.0", "publisher": "JDBS",
       "contact": "x@example.org"}


def article(**kw):
    a = {"id": "2026-0001", "_title": "Obadiah and Edom", "_text": "Obad 3 mentions pride.",
         "authors": [{"name": "Ada Lovelace", "kind": "human"}, {"name": "Model X", "kind": "ai"}],
         "abstract": "A study of Obadiah.", "keywords": ["Obadiah", "Edom"], "section": "articles",
         "publication": {"published": "2026-12-01", "issue": "1-1", "article_number": "e0001"},
         "doi": "10.1234/jdbs.2026.1", "language": "en", "_books": ["obadiah"],
         "_citation": {"url": "https://example.org/articles/2026-0001/"}}
    a.update(kw)
    return a


def test_search_record_folds_hebrew_and_marks_ai():
    a = article(_text="בְּרֵאשִׁית")
    rec = discovery.search_record(a)
    assert rec["kind"] == "ai" and rec["year"] == "2026" and rec["books"] == ["obadiah"]
    assert "ּ" not in rec["folded"] and "ְ" not in rec["folded"]


def test_passage_index_groups_by_book():
    idx = discovery.passage_index([article(), article(id="2026-0002", _books=["obadiah", "psalms"])])
    assert idx["obadiah"]["name"] == "Obadiah"
    assert idx["obadiah"]["articles"] == ["2026-0001", "2026-0002"]
    assert idx["psalms"]["articles"] == ["2026-0002"]


def test_bibtex_and_ris_fields():
    a = article()
    bib = discovery.bibtex(a, CFG)
    assert bib.startswith("@article{jdbs20260001,") and "doi = {10.1234/jdbs.2026.1}" in bib
    assert "author = {Ada Lovelace and Model X}" in bib and "volume = {1}" in bib
    r = discovery.ris(a, CFG)
    assert r.startswith("TY  - JOUR") and "AU  - Ada Lovelace" in r and r.rstrip().endswith("ER  -")
    assert "DA  - 2026/12/01" in r


def test_csl_json_and_sbl_citation():
    item = discovery.csl_json([article()], CFG)[0]
    assert item["issued"] == {"date-parts": [[2026, 12, 1]]} and item["DOI"].startswith("10.1234")
    cite = discovery.sbl_citation(article(), CFG)
    assert cite.startswith("Ada Lovelace and Model X.") and "*Journal of Digital Biblical Studies* 1 (2026): e0001." in cite


def test_galleys_lists_current_and_versions(tmp_path):
    base = tmp_path / "2026-0001"
    (base / "v2").mkdir(parents=True)
    (base / "article.html").write_text("x")
    (base / "v2" / "article.pdf").write_text("x")
    g = discovery.galleys(tmp_path, "2026-0001")
    assert set(g["current"]) == {"article.html"} and set(g["versions"]["v2"]) == {"article.pdf"}
    assert discovery.galleys(tmp_path, "9999-0000") == {"current": {}, "versions": {}}


def test_oai_static_has_records_and_identify():
    files = discovery.oai_static([article()], CFG, "https://example.org/")
    assert "<dc:title>Obadiah and Edom</dc:title>" in files["static.xml"]
    assert "oai:jdbs:2026-0001" in files["ListRecords-oai_dc.xml"]
    assert "<repositoryName>Journal of Digital Biblical Studies</repositoryName>" in files["Identify.xml"]
    assert discovery.robots("https://example.org/").startswith("User-agent: *")
