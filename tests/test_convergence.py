import json

import journal
import commands
from tests.test_commands import make, root, run  # noqa: F401
from records import load_meta, save_meta


def pt(id, status="open", cc=True, fixable=True):
    return {"id": id, "text": id, "conclusion_changing": cc, "fixable": fixable, "status": status}


def test_revise_without_fixable_blocking_point_is_downgraded():
    d = {"decision": "revise", "points": [pt("R1-1", fixable=False), pt("R1-2", cc=False)]}
    notes = journal.enforce_convergence(d, 2, [pt("R1-1"), pt("R1-2")], final=False)
    assert d["decision"] == "accept_with_corrections" and notes


def test_revise_with_fixable_open_point_stands():
    d = {"decision": "revise", "points": [pt("R1-1")]}
    assert journal.enforce_convergence(d, 2, [pt("R1-1")], final=False) == []
    assert d["decision"] == "revise"


def test_answered_points_do_not_justify_revise():
    d = {"decision": "revise", "points": [pt("R1-1", status="answered"), pt("R1-2", status="fixed")]}
    journal.enforce_convergence(d, 2, [], final=False)
    assert d["decision"] == "accept_with_corrections"


def test_final_round_never_revises():
    d = {"decision": "revise", "points": [pt("R1-1")]}
    journal.enforce_convergence(d, 3, [pt("R1-1")], final=True)
    assert d["decision"] == "accept_with_corrections"
    assert "revise" not in journal.editor_schema(final=True)["properties"]["decision"]["enum"]
    assert "revise" in journal.editor_schema()["properties"]["decision"]["enum"]


def test_only_new_blocking_points_need_a_human():
    d = {"decision": "revise", "points": [pt("R1-1", status="fixed"), pt("R2-1")]}
    journal.enforce_convergence(d, 2, [pt("R1-1")], final=False)
    assert d["needs_human_editor"] is True and d["decision"] == "revise"


def test_ledger_and_own_report_in_context(monkeypatch, tmp_path):
    sdir = tmp_path / "s"; sdir.mkdir()
    monkeypatch.setattr(journal, "submission_dir", lambda sid: sdir)
    monkeypatch.setattr(journal, "round_dir", lambda sid, n: tmp_path / f"r{n}")
    (tmp_path / "r1").mkdir()
    (tmp_path / "r1/decision.json").write_text(json.dumps(
        {"points": [pt("R1-1", fixable=False)], "corrections": ["fix 2:28"]}))
    (tmp_path / "r1/ref.json").write_text(json.dumps({"summary": "old", "weaknesses": ["w"], "recommendation": "major_revisions"}))
    ctx = journal.revision_context("x", 2)
    assert "[R1-1]" in ctx and "not fixable" in ctx and "fix 2:28" in ctx
    assert "YOUR OWN REPORT" in journal.own_previous_report("x", 2, "ref.json")
    assert journal.own_previous_report("x", 1, "ref.json") == ""
    assert journal.ledger("x", 3) == [pt("R1-1", fixable=False)]


def test_accept_with_corrections_then_resubmit_goes_to_editor_only(root):  # noqa: F811
    make(root, "decision-pending", round=3)
    rdir = root / "reviews/2026-0001/round-3"; rdir.mkdir(parents=True)
    (rdir / "decision.json").write_text(json.dumps({"decision": "accept_with_corrections", "editor": "m",
                                                    "letter": "Dear Author,\n\nok", "corrections": ["fix 2:28"]}))
    res, code = run(root, "ed", "/accept-with-corrections")
    assert code == 0 and res["status"] == "revisions-requested"
    assert "Corrections required" in res["message"] and "fix 2:28" in res["message"]
    assert load_meta("2026-0001", root)["corrections_only"] is True
    (root / "submissions/2026-0001/response-v4.md").write_text("done")
    res, code = run(root, "author1", "/resubmit")  # past max_review_rounds (3), allowed for corrections
    assert code == 0 and res["dispatch"] == "decide"
    assert load_meta("2026-0001", root)["round"] == 4


def test_revise_clears_corrections_only(root):  # noqa: F811
    make(root, "decision-pending", corrections_only=True)
    run(root, "ed", "/revise")
    assert load_meta("2026-0001", root)["corrections_only"] is False


def test_revise_on_narrowable_claims_becomes_corrections():
    """Calibration (CALIBRATION.md): overclaiming and contested evidence are corrections, not a new round."""
    p1, p2 = pt("R1-1"), pt("R1-2")
    p1["remedy"], p1["text"] = "narrow_claim", "Say 'never clearly Aramaic', not 'always Hebrew'."
    p2["remedy"] = "discuss"
    d = {"decision": "revise", "points": [p1, p2], "corrections": ["fix iota"],
         "letter": "Dear Author,\n\nPlease revise.\n\nSincerely,\nThe Editor"}
    notes = journal.enforce_convergence(d, 1, [], final=False)
    assert d["decision"] == "accept_with_corrections" and "correction" in notes[0]
    assert p1["text"] in d["corrections"] and "fix iota" in d["corrections"]
    assert "no new referee round" in d["letter"] and d["letter"].endswith("The Editor")


def test_revise_needing_new_analysis_stands():
    p = pt("R1-1"); p["remedy"] = "new_analysis"
    d = {"decision": "revise", "points": [p, {**pt("R1-2"), "remedy": "narrow_claim"}]}
    assert journal.enforce_convergence(d, 1, [], final=False) == []
    assert d["decision"] == "revise"


def test_schemas_require_remedy():
    assert "remedy" in journal.editor_schema()["properties"]["points"]["items"]["required"]
    assert "remedy" in journal.REVIEW_SCHEMA["properties"]["new_points"]["items"]["required"]


def _rev(**kw):
    p = {**pt("R1-1"), "remedy": "new_analysis", **kw}
    return {"decision": "revise", "points": [p], "letter": "Dear Author,\n\nx\n\nSincerely,\nThe Editor"}


def test_round_point_from_existing_data_is_a_narrowed_claim():
    d = _rev(uses_existing_data=True, raised_by=[1, 2])
    journal.enforce_convergence(d, 1, [], final=False)
    assert d["decision"] == "accept_with_corrections"


def test_lone_referee_point_needs_editor_justification():
    d = _rev(uses_existing_data=False, raised_by=[1], single_referee_justification="")
    journal.enforce_convergence(d, 1, [], final=False)
    assert d["decision"] == "accept_with_corrections"
    d = _rev(uses_existing_data=False, raised_by=[1], single_referee_justification="The collation is wrong.")
    journal.enforce_convergence(d, 1, [], final=False)
    assert d["decision"] == "revise"
    d = _rev(uses_existing_data=False, raised_by=[1, 3, 3], single_referee_justification="")
    journal.enforce_convergence(d, 1, [], final=False)
    assert d["decision"] == "revise"
