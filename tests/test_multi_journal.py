"""Settings that differ between journals: citation style, scripture feature, identifiers."""
import checks
import discovery
import records

ART = {"id": "2026-0001", "_title": "Ritual and Memory", "authors": [{"name": "Ada Lovelace"}],
       "publication": {"issue": "1-1", "article_number": "e0001", "date": "2026-03-01"}}
DJRS = {"title": "Digital Journal of Religious Studies", "abbrev": "DJRS",
        "citation": {"label": "Chicago", "default": "author-date"}, "features": {"scripture": False}}


def test_author_date_citation():
    c = discovery.citation(ART, DJRS)
    assert c.startswith("Ada Lovelace.") and "“Ritual and Memory.”" in c and "*Digital Journal of Religious Studies* 1: e0001" in c


def test_identity_from_abbrev():
    assert records.abbr(DJRS) == "djrs" and records.bot_name(DJRS) == "djrs-bot"
    assert records.bot_name({**DJRS, "bot_name": "custom"}) == "custom"


def test_scripture_feature_off():
    assert not records.feature("scripture", cfg=DJRS)
    res = checks.run_checks("See Gen 51:1 and John 3:16.", scripture_on=False)
    assert res["scripture_refs"] is None and res["scripture"] == []
    assert "Scripture references" not in checks.report(res) if hasattr(checks, "report") else True


def test_fixture_journal_overrides_prompt():
    p = records.prompt("reviewer")
    assert "biblical" in p.lower()          # the journal's field prompt
    assert (records.ENGINE / "prompts/core/reviewer.md").read_text().strip()[:40] in p  # plus the shared core


def test_new_journal_scaffold(tmp_path):
    import new_journal
    cfg = new_journal.scaffold(tmp_path / "j", "DJRS", "Digital Journal of Religious Studies",
                               "religious studies", "someone", prompts=records.ENGINE / "template/prompts_djrs")
    assert cfg["public_repo"] == "someone/digital-journal-of-religious-studies"
    assert cfg["citation"]["csl"] == {"author-date": "chicago-author-date.csl"}
    assert (tmp_path / "j/.github/workflows/review.yml").exists()
    assert "religious" in records.prompt("reviewer", root=tmp_path / "j").lower()
    assert (records.ENGINE / "csl/chicago-author-date.csl").exists()
