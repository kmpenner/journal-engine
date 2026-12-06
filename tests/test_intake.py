import intake

GOOD_BODY = """### Title

A Study of Obadiah

### Section

Articles

### Abstract

This article examines the structure of Obadiah and its relation to earlier prophetic texts in a detailed way across many verses.

### Keywords

Obadiah, prophecy

### Authors

- name: "Example Author"
  kind: human
  orcid: 0000-0002-1825-0097
  corresponding: true

### Submitter ORCID iD

0000-0002-1825-0097

### AI disclosure

No AI used in drafting.

### Manuscript

_No response_

### Declarations

- [x] originality
- [x] not under review elsewhere
- [x] licence agreement
- [x] AI policy
"""


def test_parse_issue_form_splits_sections():
    fields = intake.parse_issue_form(GOOD_BODY)
    assert fields["Title"] == "A Study of Obadiah"
    assert "Submitter ORCID iD" in fields


def test_declarations_require_four_boxes():
    ok, _ = intake.meta_from_form(intake.parse_issue_form(GOOD_BODY), "2026-0001", 1, "someone")
    assert ok["declarations_checked"] is True
    partial = GOOD_BODY.replace("- [x] AI policy", "- [ ] AI policy")
    meta, _ = intake.meta_from_form(intake.parse_issue_form(partial), "2026-0001", 1, "someone")
    assert meta["declarations_checked"] is False


def test_bad_orcid_fails_check():
    meta = {"id": "2026-0001", "title": "T", "section": "articles", "abstract": "x " * 40,
            "keywords": "a", "authors": [{"name": "A", "kind": "human", "orcid": "0000-0002-1825-0098"}],
            "submitter_orcid": "0000-0002-1825-0098", "submitter": "someone",
            "ai_disclosure": "none", "declarations_checked": True, "status": "submitted"}
    result = intake.check(meta, "word " * 2000, others=[], check_orcid=False)
    assert result["state"] != "submitted"
    assert any("ORCID" in e for e in result["errors"])


def test_duplicate_manuscript_is_flagged():
    text = " ".join(f"word{i}" for i in range(400))
    assert intake.jaccard(intake.shingles(text), intake.shingles(text)) == 1.0


def test_title_falls_back_to_issue_title():
    body = GOOD_BODY.replace("### Title\n\nA Study of Obadiah\n\n", "")
    meta, _ = intake.meta_from_form(intake.parse_issue_form(body), "2026-0009", 9, "someone",
                                    "[Submission] A Study of Obadiah")
    assert meta["title"] == "A Study of Obadiah"
    meta, _ = intake.meta_from_form(intake.parse_issue_form(GOOD_BODY), "2026-0009", 9, "someone", "[Submission] Other")
    assert meta["title"] == "A Study of Obadiah"


def test_word_limit_skips_bibliography_and_appendices():
    ms = "# Body\n\n" + "a " * 10 + "\n\n# Works Cited\n\n" + "b " * 50 + \
         "\n\n# Appendix: Data\n\n" + "c " * 50 + "\n\n## Table\n\n" + "d " * 5 + "\n\n# Afterword\n\n" + "e " * 3
    assert len(intake.words(intake.counted_text(ms))) == 1 + 10 + 1 + 3


def test_resubmission_after_rejection_is_not_a_duplicate():
    old = {"id": "2026-0002", "submitter_github": "me", "status": "rejected"}
    assert intake.is_resubmission({"submitter_github": "me"}, old)
    assert not intake.is_resubmission({"submitter_github": "other"}, old)
    assert not intake.is_resubmission({"submitter_github": "me"}, {**old, "status": "in-review"})


def test_manuscript_subheadings_stay_in_manuscript():
    body = GOOD_BODY.replace("### Declarations", "### Not a label\n\nMore text.\n\n### Declarations")
    fields = intake.parse_issue_form(body)
    assert "### Not a label" in fields["Manuscript"] and "More text." in fields["Manuscript"]
    assert "Not a label" not in fields
