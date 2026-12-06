import datetime
import json

import pytest

import reminders
from records import dump_yaml, load_meta, save_meta


@pytest.fixture
def root(tmp_path):
    dump_yaml({"limits": {"review_timeout_days": 10}}, tmp_path / "config/journal.yml")
    return tmp_path


def sub(root, sid, **kw):
    meta = {"id": sid, "status": "in-review", "round": 1, "history": [], "assigned_reviewers": []}
    meta.update(kw)
    save_meta(sid, meta, root)
    return meta


D = datetime.date


def test_overdue_listed_with_comment(root):
    sub(root, "2026-0001", issue_number=17, assigned_reviewers=[{"id": "rev1", "kind": "human", "due": "2026-11-01"}])
    out = reminders.run(D(2026, 11, 5), root=root)
    assert len(out["overdue"]) == 1
    entry = out["overdue"][0]
    assert entry["issue_number"] == 17 and entry["reviewer"] == "rev1" and entry["due"] == "2026-11-01"
    assert entry["reviewer"] == "rev1" and entry["days_overdue"] == 4
    assert "@rev1" in entry["comment"] and out["moved"] == []


def test_not_overdue_before_due_or_when_review_exists(root):
    sub(root, "2026-0001", assigned_reviewers=[{"id": "rev1", "kind": "human", "due": "2026-12-01"}])
    assert reminders.run(D(2026, 11, 5), root=root)["overdue"] == []
    rdir = root / "reviews/2026-0001/round-1"
    rdir.mkdir(parents=True)
    (rdir / "rev1.json").write_text("{}")
    assert reminders.run(D(2026, 12, 30), root=root)["overdue"] == []


def test_timeout_moves_to_decision_pending_only_with_apply(root):
    sub(root, "2026-0001", assigned_reviewers=[{"id": "rev1", "kind": "human", "due": "2026-10-01"}])
    dry = reminders.run(D(2026, 11, 5), root=root)
    assert dry["moved"] == ["2026-0001"] and dry["applied"] is False
    assert load_meta("2026-0001", root)["status"] == "in-review"
    reminders.run(D(2026, 11, 5), apply=True, root=root)
    meta = load_meta("2026-0001", root)
    assert meta["status"] == "decision-pending"
    assert meta["history"][-1]["event"] == "review-timeout"


def test_no_due_date_uses_assignment_history(root):
    sub(root, "2026-0001", assigned_reviewers=[{"id": "rev1", "kind": "human"}],
        history=[{"date": "2026-10-01", "event": "assigned-reviewer-rev1", "by": "se"}])
    out = reminders.run(D(2026, 10, 5), root=root)
    assert out["overdue"][0]["days_overdue"] == 4 and out["moved"] == []
    assert reminders.run(D(2026, 10, 20), root=root)["moved"] == ["2026-0001"]


def test_ai_reviewers_and_other_states_ignored(root):
    sub(root, "2026-0001", assigned_reviewers=[{"id": "m", "kind": "ai"}])
    sub(root, "2026-0002", status="desk-review",
        assigned_reviewers=[{"id": "rev1", "kind": "human", "due": "2000-01-01"}])
    out = reminders.run(D(2026, 11, 5), root=root)
    assert out["overdue"] == [] and out["moved"] == []


def test_cli_prints_json(root, capsys):
    sub(root, "2026-0001", assigned_reviewers=[{"id": "rev1", "kind": "human", "due": "2026-11-01"}])
    assert reminders.main(["--today", "2026-11-03"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert set(data) == {"today", "overdue", "moved", "applied"}
