import json

import pytest

import commands
from records import dump_yaml, load_meta, save_meta

ROLES = {"names": {"ed": "Ed Itor"}, "editors": ["ed"], "section_editors": [{"user": "se", "sections": ["articles"]}],
         "production": ["prod"], "reviewers": ["rev1", "rev2"], "trusted_submitters": []}
REVIEW = """Thanks.

```yaml
summary: Solid study.
strengths: [clear argument]
weaknesses: [thin on the Greek]
suspect_citations: []
originality: 6
soundness: 7
clarity: 8
significance: 6
recommendation: minor_revisions
```
"""


@pytest.fixture
def root(tmp_path):
    dump_yaml(ROLES, tmp_path / "config/roles.yml")
    dump_yaml({"limits": {"max_review_rounds": 3}}, tmp_path / "config/journal.yml")
    return tmp_path


def make(root, status, **extra):
    meta = {"id": "2026-0001", "title": "T", "section": "articles", "submitter_github": "author1",
            "status": status, "round": 1, "assigned_reviewers": [], "history": [],
            "authors": [{"name": "Ann Writer", "corresponding": True}, {"name": "Bo Other"}]}
    meta.update(extra)
    save_meta("2026-0001", meta, root)
    return meta


def run(root, actor, body, apply=True):
    body_text = body if body.startswith("/") else f"/{body}"
    return commands.run(actor, "2026-0001", body_text, apply=apply, root=root)


def test_unknown_command_exits_2(root):
    make(root, "submitted")
    res, code = commands.run("ed", "2026-0001", "hello", root=root)
    assert code == 2 and res["ok"] is False


def test_role_refusal_writes_nothing(root):
    make(root, "decision-pending")
    res, code = run(root, "rev1", "/accept")
    assert code == 1 and res["ok"] is False
    assert load_meta("2026-0001", root)["status"] == "decision-pending"


def test_state_refusal(root):
    make(root, "submitted")
    res, code = run(root, "ed", "/accept")
    assert code == 1 and "not allowed in state" in res["message"]


def test_accept_writes_status_and_label(root):
    make(root, "decision-pending", needs_human_editor=True)
    res, code = run(root, "ed", "/accept")
    assert code == 0
    assert res["status"] == "accepted"
    assert "needs-human-editor" in res["labels"] and "status:accepted" in res["labels"]


def test_ai_recommendation_label_while_pending(root):
    make(root, "decision-pending", ai_recommendation="revise")
    res, code = commands.run("se", "2026-0001", "/assign-ai-reviewers", apply=False, root=root)
    assert code == 1  # decision-pending does not allow it
    meta = load_meta("2026-0001", root)
    assert "ai-recommends:revise" in commands.labels_for(meta, "decision-pending")


def test_dry_run_does_not_write(root):
    make(root, "submitted")
    res, code = run(root, "se", "/triage-ok", apply=False)
    assert code == 0 and res["dispatch"] == "screen" and res["status"] == "desk-screen"
    assert load_meta("2026-0001", root)["status"] == "submitted"


def test_triage_ok_dispatches_screen(root):
    make(root, "submitted")
    res, code = run(root, "se", "/triage-ok")
    assert code == 0 and res["dispatch"] == "screen"
    assert load_meta("2026-0001", root)["status"] == "desk-screen"


def test_withdraw_only_by_submitter(root):
    make(root, "in-review")
    res, code = run(root, "someone-else", "/withdraw")
    assert code == 1
    res, code = run(root, "author1", "/withdraw")
    assert code == 0 and res["status"] == "withdrawn"


def test_resubmit_needs_response_and_bumps_round(root):
    make(root, "revisions-requested")
    res, code = run(root, "author1", "/resubmit")
    assert code == 1 and "response-v2.md" in res["message"]
    (root / "submissions/2026-0001/response-v2.md").write_text("Reply.")
    res, code = run(root, "author1", "/resubmit")
    meta = load_meta("2026-0001", root)
    assert code == 0 and meta["round"] == 2 and meta["status"] == "in-review" and res["dispatch"] == "review"


def test_resubmit_respects_max_rounds(root):
    make(root, "revisions-requested", round=3)
    (root / "submissions/2026-0001/response-v4.md").write_text("x")
    res, code = run(root, "author1", "/resubmit")
    assert code == 1 and "max_review_rounds" in res["message"]


def test_rescreen_from_desk_rejected(root):
    make(root, "desk-rejected")
    res, code = run(root, "ed", "/rescreen")
    assert code == 0 and res["dispatch"] == "screen" and res["status"] == "desk-screen"


def test_assign_reviewer_with_due_date(root):
    make(root, "in-review")
    res, code = run(root, "se", "/assign-reviewer @rev1 due:2026-12-01")
    assert code == 0
    rec = load_meta("2026-0001", root)["assigned_reviewers"]
    assert rec == [{"id": "rev1", "kind": "human", "due": "2026-12-01"}]
    assert "@rev1" in res["message"]


def test_assign_reviewer_rejects_non_reviewer_and_bad_date(root):
    make(root, "in-review")
    assert run(root, "se", "/assign-reviewer @stranger")[1] == 1
    assert run(root, "se", "/assign-reviewer @rev1 due:2026-13-40")[1] == 1
    assert load_meta("2026-0001", root)["assigned_reviewers"] == []


def test_review_requires_assignment(root):
    make(root, "in-review")
    res, code = run(root, "rev1", "/review\n" + REVIEW)
    assert code == 1


def test_review_saved_for_assigned_reviewer(root):
    make(root, "in-review", assigned_reviewers=[{"id": "rev1", "kind": "human"}])
    res, code = run(root, "rev1", "/review\n" + REVIEW)
    assert code == 0, res
    path = root / "reviews/2026-0001/round-1/rev1.json"
    data = json.loads(path.read_text())
    assert data["reviewer"] == "rev1" and data["kind"] == "human" and data["round"] == 1
    assert data["recommendation"] == "minor_revisions"


def test_review_schema_violation_is_refused(root):
    make(root, "in-review", assigned_reviewers=[{"id": "rev1", "kind": "human"}])
    bad = REVIEW.replace("originality: 6\n", "").replace("minor_revisions", "maybe")
    res, code = run(root, "rev1", "/review\n" + bad)
    assert code == 1 and "originality" in res["message"] and "recommendation" in res["message"]
    assert not (root / "reviews/2026-0001/round-1/rev1.json").exists()


def test_review_block_must_exist_and_parse(root):
    make(root, "in-review", assigned_reviewers=[{"id": "rev1", "kind": "human"}])
    assert run(root, "rev1", "/review")[1] == 1
    assert run(root, "rev1", "/review\n```yaml\n: : [\n```")[1] == 1


def test_review_json_block_accepted(root):
    make(root, "in-review", assigned_reviewers=[{"id": "rev2", "kind": "human"}])
    body = "/review\n```json\n" + json.dumps({
        "summary": "s", "strengths": [], "weaknesses": [], "originality": 1, "soundness": 2,
        "clarity": 3, "significance": 4, "recommendation": "reject"}) + "\n```\n"
    res, code = commands.run("rev2", "2026-0001", body, apply=True, root=root)
    assert code == 0 and (root / "reviews/2026-0001/round-1/rev2.json").exists()


def test_review_cannot_be_submitted_twice(root):
    make(root, "in-review", assigned_reviewers=[{"id": "rev1", "kind": "human"}])
    assert run(root, "rev1", "/review\n" + REVIEW)[1] == 0
    assert run(root, "rev1", "/review\n" + REVIEW)[1] == 1


def test_approve_proof_by_author(root):
    make(root, "proofing")
    assert run(root, "ed", "/approve-proof")[1] == 1
    assert run(root, "author1", "/approve-proof")[1] == 0
    assert (root / "production/2026-0001/proof-approved.yml").exists()


def test_build_galleys_needs_article_and_production_role(root):
    make(root, "copyediting")
    assert run(root, "author1", "/build-galleys")[1] == 1
    assert run(root, "prod", "/build-galleys")[1] == 1  # no article.md yet
    (root / "production/2026-0001").mkdir(parents=True)
    (root / "production/2026-0001/article.md").write_text("x")
    res, code = run(root, "prod", "/build-galleys")
    assert code == 0 and res["dispatch"] == "production" and res["status"] == "proofing"


def test_copyedit_by_production_and_editor(root):
    make(root, "accepted")
    res, code = run(root, "prod", "/copyedit")
    assert code == 0 and res["dispatch"] == "production"
    make(root, "accepted")
    assert run(root, "ed", "/copyedit")[1] == 0


def test_budget_override_records_editor(root):
    make(root, "in-review")
    assert run(root, "se", "/budget-override")[1] == 1
    assert run(root, "ed", "/budget-override")[1] == 0
    assert load_meta("2026-0001", root)["budget_override"]["by"] == "ed"


def test_schedule_requires_proof_and_creates_issue(root):
    make(root, "proofing")
    assert run(root, "ed", "/schedule 1-1")[1] == 1  # no proof approval yet
    (root / "production/2026-0001").mkdir(parents=True)
    (root / "production/2026-0001/proof-approved.yml").write_text("approved_by: author1\n")
    res, code = run(root, "ed", "/schedule 1-1")
    assert code == 0 and res["status"] == "scheduled"
    issue = json_free_issue(root)
    assert issue["status"] == "future"
    assert issue["toc"] == [{"section": "articles", "items": ["2026-0001"]}]
    assert load_meta("2026-0001", root)["publication"]["issue"] == "1-1"


def json_free_issue(root):
    from records import load_yaml
    return load_yaml(root / "issues/1-1.yml")


def test_schedule_rejects_bad_slug(root):
    make(root, "proofing")
    (root / "production/2026-0001").mkdir(parents=True)
    (root / "production/2026-0001/proof-approved.yml").write_text("x: 1\n")
    assert run(root, "ed", "/schedule one")[1] == 1


def test_publish_issue_assigns_numbers_and_publishes(root):
    make(root, "scheduled", publication={"issue": "1-1", "pages": None, "published": None, "article_number": None})
    make2 = {"id": "2026-0002", "section": "articles", "status": "scheduled", "history": [],
             "publication": {"issue": "1-1"}, "submitter_github": "x", "authors": []}
    save_meta("2026-0002", make2, root)
    dump_yaml({"volume": 1, "number": 1, "year": 2027, "status": "future", "published": None,
               "toc": [{"section": "articles", "items": ["2026-0001", "2026-0002"]}]}, root / "issues/1-1.yml")
    res, code = run(root, "ed", "/publish-issue 1-1")
    assert code == 0, res
    assert res["dispatch"] == "publish" and res["status"] == "published"
    a = load_meta("2026-0001", root)
    b = load_meta("2026-0002", root)
    assert a["status"] == "published" and a["publication"]["article_number"] == "e0001"
    assert b["publication"]["article_number"] == "e0002"
    assert a["publication"]["published"] and a["publication"]["issue"] == "1-1"
    from records import load_yaml
    assert load_yaml(root / "issues/1-1.yml")["status"] == "published"


def test_publish_issue_refuses_unscheduled_article_and_writes_nothing(root):
    make(root, "scheduled")
    save_meta("2026-0002", {"id": "2026-0002", "section": "articles", "status": "proofing", "history": [],
                            "submitter_github": "x", "authors": []}, root)
    dump_yaml({"volume": 1, "number": 1, "year": 2027, "status": "future", "published": None,
               "toc": [{"section": "articles", "items": ["2026-0001", "2026-0002"]}]}, root / "issues/1-1.yml")
    res, code = run(root, "ed", "/publish-issue 1-1")
    assert code == 1 and "2026-0002" in res["message"] and "not scheduled" in res["message"]
    assert load_meta("2026-0001", root)["status"] == "scheduled"


def test_publish_issue_only_editor(root):
    make(root, "scheduled")
    assert run(root, "se", "/publish-issue 1-1")[1] == 1


def test_numbering_continues_across_issues_in_volume(root):
    make(root, "scheduled", publication={"issue": "1-1", "article_number": "e0001"})
    dump_yaml({"volume": 1, "number": 2, "year": 2027, "status": "future", "published": None,
               "toc": [{"section": "articles", "items": ["2026-0002"]}]}, root / "issues/1-2.yml")
    save_meta("2026-0002", {"id": "2026-0002", "section": "articles", "status": "scheduled", "history": [],
                            "publication": {"issue": "1-2"}, "submitter_github": "x", "authors": []}, root)
    save_meta("2026-0001", {"id": "2026-0001", "section": "articles", "status": "published", "history": [],
                            "publication": {"issue": "1-1", "article_number": "e0001"},
                            "submitter_github": "x", "authors": []}, root)
    res, code = commands.run("ed", "2026-0002", "/publish-issue 1-2", apply=True, root=root)
    assert code == 0
    assert load_meta("2026-0002", root)["publication"]["article_number"] == "e0002"


def _round1(root):
    d = root / "reviews/2026-0001/round-1"
    d.mkdir(parents=True)
    review = {"summary": "Sound study.", "strengths": ["Data"], "weaknesses": ["Circularity"],
              "originality": 6, "soundness": 4, "clarity": 7, "significance": 5,
              "recommendation": "major_revisions"}
    (d / "ai_model-x.json").write_text(json.dumps({**review, "model": "model-x", "reviewer": "model-x"}))
    (d / "rev1.json").write_text(json.dumps({**review, "reviewer": "rev1", "kind": "human",
                                             "recommendation": "minor_revisions"}))
    (d / "decision.json").write_text(json.dumps({"decision": "revise", "letter": "Dear Author,\n\nPlease revise.\n\nSincerely,\nThe Editor",
                                                 "editor": "model-y"}))
    return d


def test_revise_sends_letter_with_all_reports(root):
    make(root, "decision-pending")
    d = _round1(root)
    res, code = run(root, "ed", "/revise\nPlease start with the database.")
    assert code == 0
    msg = res["message"]
    assert "Revise and resubmit" in msg and "Please start with the database." in msg
    assert "Please revise." in msg and "model-y" in msg and "Dear Author" not in msg and "The Editor" not in msg
    assert "Dear Ann Writer," in msg and "Ed Itor" in msg
    assert "Reviewer 1 (AI-generated by model-x)" in msg and "Reviewer 2 (human)" in msg
    assert "rev1" not in msg  # human reviewers stay anonymous
    assert "Circularity" in msg and "/resubmit" in msg
    assert (d / "decision-letter.md").read_text() == msg
    assert json.loads((d / "human_decision.json").read_text())["decision"] == "revise"


def test_decision_dry_run_writes_no_letter(root):
    make(root, "decision-pending")
    d = _round1(root)
    res, _ = run(root, "ed", "/reject out of scope", apply=False)
    assert "Reject" in res["message"] and "out of scope" in res["message"]
    assert not (d / "decision-letter.md").exists()


def test_decision_without_reviews(root):
    make(root, "decision-pending")
    res, code = run(root, "ed", "/accept")
    assert code == 0 and "No reviewers' reports" in res["message"]


def test_typo_gets_a_suggestion(root):
    make(root, "revisions-requested")
    res, code = run(root, "author1", "/resbmit")
    assert code == 1 and "/resubmit" in res["message"]
    res, code = run(root, "author1", "/usr/bin is a path")
    assert code == 2
