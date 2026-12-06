import journal


def test_revision_context(monkeypatch, tmp_path):
    sdir, prev = tmp_path / "s", tmp_path / "r1"
    sdir.mkdir(); prev.mkdir()
    monkeypatch.setattr(journal, "submission_dir", lambda sid: sdir)
    monkeypatch.setattr(journal, "round_dir", lambda sid, n: tmp_path / f"r{n}")
    assert journal.revision_context("x", 1) == ""
    (prev / "letter.md").write_text("AI draft")
    (sdir / "response-v2.md").write_text("my answers")
    ctx = journal.revision_context("x", 2)
    assert "AI draft" in ctx and "my answers" in ctx
    (prev / "decision-letter.md").write_text("sent letter")
    ctx = journal.revision_context("x", 2)
    assert "sent letter" in ctx and "AI draft" not in ctx
