import build


def test_build_sample_writes_site(tmp_path):
    out = tmp_path / "site"
    build.build(out, include_sample=True)
    assert (out / "index.html").exists()
    assert (out / "feed.xml").exists()
    assert (out / ".nojekyll").exists()
    assert any((out / "articles").rglob("index.html"))


def test_build_with_zero_articles(tmp_path):
    out = tmp_path / "site"
    build.build(out, include_sample=False)
    assert (out / "index.html").exists()
    assert not any((out / "articles").rglob("index.html"))
