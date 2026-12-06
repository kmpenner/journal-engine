#!/usr/bin/env python3
"""Deadlines for human referees (SPEC §6.2, reminders.yml).

Usage:
  reminders.py [--apply] [--today YYYY-MM-DD]

For every submission in-review, lists human reviewer assignments with no review yet for the current
round. An assignment is overdue after its due date (or, without one, after the date it was assigned).
A submission whose overdue assignments are older than config/journal.yml limits.review_timeout_days
is moved on to decision-pending (only with --apply; the history records the timeout).
Prints JSON: {"today", "overdue": [...], "moved": [...], "applied"}. Each overdue entry carries a
"comment" the workflow can post as a reminder. Makes no LLM calls and no network calls.
"""
import argparse
import datetime
import json
import sys

from records import ROOT, add_history, all_submission_ids, load_meta, load_yaml, save_meta


def _assigned_on(meta, login):
    """Date of the 'assigned-reviewer-<login>' history entry, or None."""
    for h in meta.get("history") or []:
        if h.get("event") == f"assigned-reviewer-{login}":
            return datetime.date.fromisoformat(str(h["date"]))
    return None


def _review_timeout(root):
    jcfg = load_yaml(root / "config/journal.yml", {}) or {}
    return int((jcfg.get("limits") or {}).get("review_timeout_days", 28))


def scan(today, root=ROOT):
    """Return (overdue entries, submissions to move). Pure: writes nothing."""
    timeout = _review_timeout(root)
    overdue, move = [], []
    for sid in all_submission_ids(root):
        meta = load_meta(sid, root)
        if meta.get("status") != "in-review":
            continue
        rnd = meta.get("round", 1)
        rdir = root / "reviews" / sid / f"round-{rnd}"
        worst = 0
        for a in meta.get("assigned_reviewers") or []:
            if a.get("kind") != "human":
                continue
            login = a["id"]
            if (rdir / f"{login}.json").exists():
                continue
            due = a.get("due")
            if due:
                deadline = datetime.date.fromisoformat(str(due))
            else:
                assigned = _assigned_on(meta, login) or today
                deadline = assigned
            if today <= deadline:
                continue
            days = (today - deadline).days
            worst = max(worst, days)
            overdue.append({
                "id": sid, "issue_number": meta.get("issue_number"), "reviewer": login, "round": rnd,
                "due": str(deadline), "days_overdue": days,
                "comment": f"@{login} the review for {sid} (round {rnd}) was due {deadline.isoformat()}. "
                           "Please post it with /review, or ask an editor for an extension.",
            })
        if worst > timeout:
            move.append(sid)
    return overdue, move


def run(today, apply=False, root=ROOT):
    overdue, move = scan(today, root)
    if apply:
        for sid in move:
            meta = load_meta(sid, root)
            add_history(meta, "review-timeout", "reminders.py", status="decision-pending")
            save_meta(sid, meta, root)
    return {"today": today.isoformat(), "overdue": overdue, "moved": move, "applied": bool(apply)}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--today", help="YYYY-MM-DD (default: today)")
    a = ap.parse_args(argv)
    today = datetime.date.fromisoformat(a.today) if a.today else datetime.date.today()
    print(json.dumps(run(today, apply=a.apply), indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
