"""Offline checks of the M5 outputs. build.py runs against the bundled fictional sample only."""
import json

import build
from records import ENGINE


def test_sample_build_writes_discovery_outputs(tmp_path):
    out = tmp_path / "site"
    build.build(out, include_sample=True)
    for rel in ["search/index.html", "search-index.json", "passages/index.html", "atom.xml", "robots.txt",
                "export/articles.bib", "export/articles.ris", "export/articles.csl.json",
                "api/issues.json", "oai/static.xml", "oai/Identify.xml", "oai/ListMetadataFormats.xml",
                "articles/2000-0001/article.bib", "articles/2000-0001/article.ris"]:
        assert (out / rel).exists(), rel
    docs = json.loads((out / "search-index.json").read_text())
    assert [d["id"] for d in docs] == ["2000-0001"]
    html = (out / "articles/2000-0001/index.html").read_text()
    assert "SBL" in html and "article.bib" in html


def test_search_page_uses_pinned_minisearch_and_no_network_in_tests():
    text = (ENGINE / "templates/search.html").read_text()
    assert "minisearch@7.1.0" in text and "cdn.jsdelivr.net" in text


def test_robots_points_to_sitemap(tmp_path):
    out = tmp_path / "site"
    build.build(out, include_sample=False)
    assert "Sitemap:" in (out / "robots.txt").read_text()


def test_dashboard_is_read_only_and_only_calls_github_api(tmp_path):
    out = tmp_path / "site"
    build.build(out, include_sample=False)
    text = (out / "dashboard/index.html").read_text()
    assert 'var REPO = "example/djbs-editorial"' in text
    assert 'var API = "https://api.github.com/repos/" + REPO' in text
    assert "sessionStorage" in text
    # Read only: no write verbs, and the only fetch call goes to the API constant.
    for verb in ["POST", "PATCH", "PUT", "DELETE"]:
        assert f'method: "{verb}"' not in text and f"method: '{verb}'" not in text
    assert text.count("fetch(") == 1 and "fetch(API" in text
