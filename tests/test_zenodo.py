import io
import json

import pytest

import zenodo
from records import load_meta, save_meta


class FakeZenodo:
    def __init__(self):
        self.calls = []

    def __call__(self, req, timeout=None):
        self.calls.append((req.get_method(), req.full_url, req.headers.get("Authorization")))
        url = req.full_url
        if url.endswith("/deposit/depositions") and req.get_method() == "POST":
            body = {"id": 7, "links": {"bucket": "https://sandbox.zenodo.org/api/files/abc"}}
        elif url.endswith("/actions/publish"):
            body = {"id": 7, "record_id": 7, "doi": "10.5072/zenodo.7"}
        else:
            body = {}
        return io.BytesIO(json.dumps(body).encode())


@pytest.fixture
def root(tmp_path):
    (tmp_path / "config").mkdir()
    (tmp_path / "config/journal.yml").write_text("title: JDBS\nbase_url: https://example.org/jdbs/\n")
    (tmp_path / "submissions/2026-0001").mkdir(parents=True)
    save_meta("2026-0001", {"id": "2026-0001", "status": "published", "title": "T", "abstract": "A",
                            "keywords": ["k"], "authors": [{"name": "Ken M. Penner", "kind": "human",
                                                            "orcid": "0000-0002-1825-0097"}],
                            "publication": {"issue": "1-1", "published": "2026-11-04", "article_number": "1"}},
              tmp_path)
    (tmp_path / "production/2026-0001").mkdir(parents=True)
    (tmp_path / "production/2026-0001/article.pdf").write_bytes(b"%PDF")
    return tmp_path


def test_deposit_refuses_without_token(root):
    with pytest.raises(SystemExit):
        zenodo.deposit_all(root, env={})


def test_deposit_writes_doi_and_is_idempotent(root):
    fake = FakeZenodo()
    done = zenodo.deposit_all(root, env={"ZENODO_TOKEN": "t", "ZENODO_SANDBOX": "1"}, opener=fake)
    assert done == [{"id": "2026-0001", "doi": "10.5072/zenodo.7"}]
    meta = load_meta("2026-0001", root)
    assert meta["doi"] == "10.5072/zenodo.7" and meta["zenodo"]["sandbox"] is True
    assert all(c[1].startswith("https://sandbox.zenodo.org/") for c in fake.calls)
    assert any("2026-0001-article.pdf" in c[1] for c in fake.calls)
    assert zenodo.deposit_all(root, env={"ZENODO_TOKEN": "t"}, opener=fake) == []


def test_metadata_shape(root):
    meta = load_meta("2026-0001", root)
    m = zenodo.metadata(meta, {"title": "JDBS", "base_url": "https://example.org/jdbs/"})
    assert m["creators"] == [{"name": "Penner, Ken M.", "orcid": "0000-0002-1825-0097"}]
    assert m["license"] == "cc-by-4.0" and m["journal_volume"] == "1" and m["journal_issue"] == "1"
    assert m["related_identifiers"][0]["identifier"] == "https://example.org/jdbs/articles/2026-0001/"
