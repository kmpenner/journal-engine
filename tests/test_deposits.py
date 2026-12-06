"""Offline tests for crossref.py and doaj.py. Nothing here opens a connection."""
import datetime
import xml.etree.ElementTree as ET

import pytest

import crossref
import doaj

CFG = {"abbrev": "JDBS", "title": "Journal of Digital Biblical Studies", "issn_online": "1234-5678", "publisher": "JDBS",
       "contact": "x@example.org", "doi_prefix": "10.5555", "base_url": "https://example.org/j/",
       "licence": "CC-BY-4.0"}
NS = {"c": "http://www.crossref.org/schema/5.3.1"}


def article(sid="2026-0001", **kw):
    a = {"id": sid, "title": "Obadiah and Edom", "status": "published",
         "authors": [{"name": "Ada King Lovelace", "kind": "human", "orcid": "0000-0002-1825-0097"},
                     {"name": "Model X", "kind": "ai"}],
         "publication": {"issue": "1-1", "published": "2026-12-01", "article_number": "e0001"},
         "abstract": "Abstract.", "keywords": ["Obadiah"], "language": "en"}
    a.update(kw)
    return a


def test_article_doi_from_prefix_pattern_and_explicit_doi():
    assert crossref.article_doi(article(), CFG) == "10.5555/jdbs.2026.1"
    assert crossref.article_doi(article(doi="10.1/x"), CFG) == "10.1/x"
    assert crossref.article_doi(article(), {"base_url": "/"}) is None


def test_split_name_keeps_middle_names_in_given_name():
    assert crossref.split_name("Ada King Lovelace") == ("Ada King", "Lovelace")
    assert crossref.split_name("Plato") == ("", "Plato")


def test_deposit_xml_is_well_formed_and_has_doi_and_orcid():
    when = datetime.datetime(2026, 12, 2, 10, 0, 0, tzinfo=datetime.timezone.utc)
    xml = crossref.deposit_xml("1-1", [article()], CFG, batch_id="b1", when=when)
    root = ET.fromstring(xml.split("?>", 1)[1])
    assert root.find("c:head/c:doi_batch_id", NS).text == "b1"
    assert root.find(".//c:doi_data/c:doi", NS).text == "10.5555/jdbs.2026.1"
    assert root.find(".//c:journal_article/c:contributors/c:person_name[@sequence='first']/c:surname", NS).text == "Lovelace"
    assert root.find(".//c:journal_issue/c:issue", NS).text == "1"
    assert "orcid.org/0000-0002-1825-0097" in xml


def test_articles_without_doi_are_skipped():
    xml = crossref.deposit_xml("1-1", [article(), article("2026-0002", publication={"issue": "1-1"})], CFG)
    assert xml.count("<journal_article ") == 1


def test_deposit_refuses_without_credentials_and_never_opens(monkeypatch):
    called = []
    with pytest.raises(RuntimeError):
        crossref.deposit("<x/>", "f.xml", env={}, opener=lambda *a, **k: called.append(a))
    assert called == []


def test_deposit_posts_only_with_credentials_using_injected_opener():
    class Resp:
        status = 200

        def read(self):
            return b"SUCCESS"

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False
    seen = {}

    def fake(req, timeout):
        seen["url"] = req.full_url
        seen["body"] = req.data
        return Resp()
    status, text = crossref.deposit("<x/>", "f.xml",
                                    env={"CROSSREF_LOGIN_ID": "id", "CROSSREF_LOGIN_PASSWORD": "pw"}, opener=fake)
    assert (status, text) == (200, "SUCCESS")
    assert seen["url"] == crossref.DEPOSIT_URL and b'name="login_passwd"' in seen["body"]


def test_main_writes_crossref_without_deposit(tmp_path, monkeypatch):
    from records import dump_yaml, save_meta
    dump_yaml(CFG, tmp_path / "config/journal.yml")
    (tmp_path / "issues").mkdir()
    dump_yaml({"volume": 1, "number": 1, "year": 2026, "status": "published"}, tmp_path / "issues/1-1.yml")
    save_meta("2026-0001", article(), tmp_path)
    monkeypatch.setattr(crossref, "ROOT", tmp_path)
    monkeypatch.setattr(crossref.urllib.request, "urlopen", lambda *a, **k: pytest.fail("network used"))
    monkeypatch.delenv("CROSSREF_LOGIN_ID", raising=False)
    assert crossref.main(["1-1", "--out", str(tmp_path / "out")]) == 0
    assert (tmp_path / "out/crossref-1-1.xml").exists()
    assert crossref.main(["1-1", "--out", str(tmp_path / "out"), "--deposit"]) == 2


def test_doaj_records_per_article():
    xml = doaj.doaj_xml("1-1", [article()], CFG)
    root = ET.fromstring(xml.split("?>", 1)[1])
    rec = root.find("record")
    assert rec.findtext("doi") == "10.5555/jdbs.2026.1"
    assert rec.findtext("volume") == "1" and rec.findtext("publicationDate") == "2026-12-01"
    assert [x.text for x in rec.findall("authors/author")] == ["Ada King Lovelace", "Model X"]
    assert rec.findtext("fulltextUrl") == "https://example.org/j/articles/2026-0001/"
