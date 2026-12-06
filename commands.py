#!/usr/bin/env python3
"""Slash-command router for submission issues (SPEC §6.1). Run by commands.yml; never runs LLM calls.

Usage:
  commands.py --actor LOGIN --id 2026-0007 --body-file FILE [--apply]

Reads the first slash command in the comment body and checks the actor's role for that command
(SPEC §3). Prints JSON: {"ok", "command", "message", "dispatch", "status", "labels"}.
With --apply, writes the change (meta.yml, reviews/, issues/, production/) so the workflow can commit it.
"dispatch" names the step the workflow runs next (screen, review, decide, production, publish) or null.
"labels" is what the workflow sets on the issue: status:<state>, needs-human-editor, and
ai-recommends:<decision> while an AI recommendation awaits a human (SPEC §3, §6.2).
Exit codes: 0 done, 1 refused (role or state), 2 no command.
"""
import argparse
import datetime
import difflib
import json
import re
import sys
from pathlib import Path

import yaml

from journal import REVIEW_SCHEMA
from records import ROOT, add_history, dump_yaml, load_meta, load_yaml, save_meta, submission_dir

ACTIVE = {"submitted", "desk-screen", "desk-review", "in-review", "decision-pending",
          "revisions-requested", "accepted", "copyediting", "proofing", "scheduled"}

COMMANDS = {
    # command: (minimum role, allowed states, new status or None, dispatch step or None)
    "/triage-ok": ("section_editor", {"submitted"}, "desk-screen", "screen"),
    "/assign-reviewer": ("section_editor", {"desk-review", "in-review"}, None, None),
    "/assign-ai-reviewers": ("section_editor", {"desk-review", "in-review"}, None, "review"),
    "/review": ("assigned_reviewer", {"in-review"}, None, None),
    "/decide": ("section_editor", {"in-review"}, None, "decide"),
    "/accept": ("editor", {"decision-pending", "revisions-requested"}, "accepted", None),
    "/revise": ("editor", {"decision-pending"}, "revisions-requested", None),
    "/accept-with-corrections": ("editor", {"decision-pending"}, "revisions-requested", None),
    "/reject": ("editor", {"decision-pending", "desk-review", "in-review"}, "rejected", None),
    "/resubmit": ("author", {"revisions-requested"}, "in-review", "review"),
    "/withdraw": ("author", {"submitted", "desk-screen", "desk-review", "in-review", "decision-pending",
                             "revisions-requested"}, "withdrawn", None),
    "/rescreen": ("editor", {"desk-rejected"}, "desk-screen", "screen"),
    "/budget-override": ("editor", ACTIVE, None, None),
    "/copyedit": ("production", {"accepted", "copyediting"}, "copyediting", "production"),
    "/build-galleys": ("production", {"copyediting", "proofing"}, "proofing", "production"),
    "/approve-proof": ("author", {"proofing"}, None, None),
    "/schedule": ("editor", {"proofing"}, "scheduled", None),
    "/publish-issue": ("editor", {"scheduled"}, None, "publish"),
}
COMMAND_RE = re.compile(r"^\s*(/[a-z-]+)\b(.*)$", re.M)
FENCE_RE = re.compile(r"^```[ \t]*(?:yaml|yml|json)?[ \t]*\n(.*?)\n^```", re.M | re.S)
ISSUE_SLUG_RE = re.compile(r"^(\d+)-(\d+)$")
ASSIGN_USER_RE = re.compile(r"@([A-Za-z0-9-]+)")
DUE_RE = re.compile(r"due:(\d{4}-\d{2}-\d{2})")
RECOMMENDATIONS = REVIEW_SCHEMA["properties"]["recommendation"]["enum"]
SCORE_KEYS = ["originality", "soundness", "clarity", "significance"]


def roles_of(login, roles):
    """Return the set of roles held by a GitHub login: editor, section_editor, production, reviewer."""
    out = set()
    if login in (roles.get("editors") or []):
        out.update({"editor", "section_editor", "production"})
    if any(s.get("user") == login for s in (roles.get("section_editors") or [])):
        out.add("section_editor")
    if login in (roles.get("production") or []):
        out.add("production")
    if login in (roles.get("reviewers") or []):
        out.add("reviewer")
    return out


def has_role(need, actor, meta, roles):
    """Role check for one command (SPEC §3). Editors hold every editorial role."""
    if need == "author":
        return actor == meta.get("submitter_github")
    if need == "assigned_reviewer":
        return any(a.get("id") == actor and a.get("kind") == "human" for a in meta.get("assigned_reviewers") or [])
    held = roles_of(actor, roles)
    if need == "editor":
        return "editor" in held
    if need == "section_editor":
        return "section_editor" in held
    if need == "production":
        return "production" in held
    return False


def labels_for(meta, status):
    out = [f"status:{status}"]
    if meta.get("needs_human_editor"):
        out.append("needs-human-editor")
    if meta.get("ai_recommendation") and status == "decision-pending":
        out.append(f"ai-recommends:{meta['ai_recommendation']}")
    return out


def _outcome(error=None, message=None, status=None, dispatch=None):
    return {"error": error, "message": message, "status": status, "dispatch": dispatch}


def _today():
    return datetime.date.today().isoformat()


def _first_arg(rest):
    return rest.split()[0] if rest.split() else ""


# ---------------------------------------------------------------- reviews (SPEC §6.1, §6.2)

def parse_review_block(body):
    """Return the parsed fenced YAML or JSON block after /review. Raises ValueError with the reason."""
    m = FENCE_RE.search(body or "")
    if not m:
        raise ValueError("no fenced YAML or JSON block found after /review")
    try:
        data = yaml.safe_load(m.group(1))
    except yaml.YAMLError as e:
        raise ValueError(f"review block does not parse: {e.__class__.__name__}")
    if not isinstance(data, dict):
        raise ValueError("review block must be a mapping")
    return data


def validate_review(data):
    """Check a review against REVIEW_SCHEMA: required keys, types and the recommendation enum."""
    problems = [f"missing required key: {k}" for k in REVIEW_SCHEMA["required"] if k not in data]
    rec = data.get("recommendation")
    if rec is not None and rec not in RECOMMENDATIONS:
        problems.append(f"recommendation must be one of {', '.join(RECOMMENDATIONS)}")
    for k in SCORE_KEYS:
        if k in data and (not isinstance(data[k], int) or isinstance(data[k], bool)):
            problems.append(f"{k} must be an integer")
    for k in ("strengths", "weaknesses", "suspect_citations"):
        if k in data and data[k] is not None and not isinstance(data[k], list):
            problems.append(f"{k} must be a list")
    if "summary" in data and not isinstance(data["summary"], str):
        problems.append("summary must be a string")
    return problems


# ---------------------------------------------------------------- handlers: validate, then write when apply

def h_assign_reviewer(ctx):
    meta, roles, apply, root = ctx["meta"], ctx["roles"], ctx["apply"], ctx["root"]
    m = ASSIGN_USER_RE.search(ctx["rest"])
    if not m:
        return _outcome(error="usage: /assign-reviewer @user [due:YYYY-MM-DD]")
    user = m.group(1)
    due = DUE_RE.search(ctx["rest"])
    due_s = due.group(1) if due else None
    if due_s:
        try:
            datetime.date.fromisoformat(due_s)
        except ValueError:
            return _outcome(error=f"due date is not a valid date: {due_s}")
    if user not in (roles.get("reviewers") or []):
        return _outcome(error=f"@{user} is not listed under reviewers in config/roles.yml")
    if any(a.get("id") == user for a in meta.get("assigned_reviewers") or []):
        return _outcome(error=f"@{user} is already assigned to {meta['id']}")
    entry = {"id": user, "kind": "human"}
    if due_s:
        entry["due"] = due_s
    if apply:
        meta.setdefault("assigned_reviewers", []).append(entry)
        add_history(meta, f"assigned-reviewer-{user}", ctx["actor"])
        save_meta(meta["id"], meta, root)
    return _outcome(message=f"@{user} assigned as reviewer" + (f", due {due_s}" if due_s else ""))


def h_review(ctx):
    meta, actor, apply, root = ctx["meta"], ctx["actor"], ctx["apply"], ctx["root"]
    try:
        data = parse_review_block(ctx["body"])
    except ValueError as e:
        return _outcome(error=str(e))
    problems = validate_review(data)
    if problems:
        return _outcome(error="review failed schema validation: " + "; ".join(problems))
    rnd = meta.get("round", 1)
    path = root / "reviews" / meta["id"] / f"round-{rnd}" / f"{actor}.json"
    if path.exists():
        return _outcome(error=f"@{actor} already submitted a review for round {rnd}")
    record = {**data, "reviewer": actor, "kind": "human", "date": _today(), "round": rnd}
    if apply:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n")
        add_history(meta, f"human-review-{actor}", actor)
        save_meta(meta["id"], meta, root)
    return _outcome(message=f"review by @{actor} recorded for round {rnd} ({data['recommendation']})")


# ---------------------------------------------------------------- handlers: author, proof, budget

def h_resubmit(ctx):
    meta, apply, root = ctx["meta"], ctx["apply"], ctx["root"]
    jcfg = load_yaml(root / "config/journal.yml", {}) or {}
    max_rounds = (jcfg.get("limits") or {}).get("max_review_rounds", 3)
    new_round = meta.get("round", 1) + 1
    corrections = bool(meta.get("corrections_only"))
    # A corrections check is done by the editor alone and may follow the final referee round.
    if new_round > max_rounds and not corrections:
        return _outcome(error=f"{meta['id']} has reached max_review_rounds ({max_rounds})")
    response = submission_dir(meta["id"], root) / f"response-v{new_round}.md"
    if not response.exists():
        return _outcome(error=f"missing author response {response.name}. Attach it (and the revised manuscript.md) "
                                      "to the /resubmit comment; see docs/author-guide.md")
    if apply:
        meta["round"] = new_round
        add_history(meta, f"resubmitted-round-{new_round}", ctx["actor"], status="in-review")
        save_meta(meta["id"], meta, root)
    if corrections:
        return _outcome(message=f"round {new_round} started: the editor will check the corrections",
                        status="in-review", dispatch="decide")
    return _outcome(message=f"round {new_round} started", status="in-review", dispatch="review")


def h_approve_proof(ctx):
    meta, apply, root = ctx["meta"], ctx["apply"], ctx["root"]
    if apply:
        pdir = root / "production" / meta["id"]
        pdir.mkdir(parents=True, exist_ok=True)
        dump_yaml({"approved_by": ctx["actor"], "date": _today()}, pdir / "proof-approved.yml")
        add_history(meta, "proof-approved", ctx["actor"])
        save_meta(meta["id"], meta, root)
    return _outcome(message="proof approved")


def h_build_galleys(ctx):
    if not (ctx["root"] / "production" / ctx["meta"]["id"] / "article.md").exists():
        return _outcome(error="production/<id>/article.md does not exist; copyedit first")
    if ctx["apply"]:
        _transition(ctx["meta"], "/build-galleys", "", ctx["actor"], "proofing", ctx["root"])
    return _outcome(status="proofing", dispatch="production", message="galleys requested")


def h_budget_override(ctx):
    meta, apply, root = ctx["meta"], ctx["apply"], ctx["root"]
    if apply:
        meta["budget_override"] = {"by": ctx["actor"], "date": _today()}
        add_history(meta, "budget-override", ctx["actor"])
        save_meta(meta["id"], meta, root)
    return _outcome(message="budget override recorded (SPEC §11.1 point 4)")


# ---------------------------------------------------------------- handlers: issues (SPEC §4.2, §6.1)

def h_schedule(ctx):
    meta, apply, root = ctx["meta"], ctx["apply"], ctx["root"]
    slug = _first_arg(ctx["rest"])
    mm = ISSUE_SLUG_RE.match(slug)
    if not mm:
        return _outcome(error="usage: /schedule <vol>-<no>")
    vol, no = int(mm.group(1)), int(mm.group(2))
    if not (root / "production" / meta["id"] / "proof-approved.yml").exists():
        return _outcome(error="proof is not approved yet (/approve-proof)")
    ipath = root / "issues" / f"{vol}-{no}.yml"
    issue = load_yaml(ipath)
    if issue and issue.get("status") == "published":
        return _outcome(error=f"issue {vol}-{no} is already published")
    if issue is None:
        issue = {"volume": vol, "number": no, "year": datetime.date.today().year, "status": "future",
                 "published": None, "toc": []}
    toc = issue.setdefault("toc", [])
    sec = meta.get("section", "articles")
    section = next((s for s in toc if s.get("section") == sec), None)
    if section is None:
        section = {"section": sec, "items": []}
        toc.append(section)
    if meta["id"] not in section.setdefault("items", []):
        section["items"].append(meta["id"])
    if apply:
        dump_yaml(issue, ipath)
        meta["publication"] = {"issue": f"{vol}-{no}", "pages": None, "published": None, "article_number": None}
        add_history(meta, f"scheduled-{vol}-{no}", ctx["actor"], status="scheduled")
        save_meta(meta["id"], meta, root)
    return _outcome(message=f"{meta['id']} added to issue {vol}-{no}", status="scheduled")


def _published_before(vol, root):
    """Count articles already published in volume `vol`, so article numbers stay continuous (SPEC §7.5)."""
    subs = root / "submissions"
    if not subs.exists():
        return 0
    n = 0
    for sid in [p.name for p in subs.iterdir()]:
        pub = (load_meta(sid, root) or {}).get("publication") or {}
        if str(pub.get("issue") or "").startswith(f"{vol}-") and pub.get("article_number"):
            n += 1
    return n


def h_publish_issue(ctx):
    meta, apply, root = ctx["meta"], ctx["apply"], ctx["root"]
    slug = _first_arg(ctx["rest"])
    mm = ISSUE_SLUG_RE.match(slug)
    if not mm:
        return _outcome(error="usage: /publish-issue <vol>-<no>")
    vol = int(mm.group(1))
    ipath = root / "issues" / f"{mm.group(1)}-{mm.group(2)}.yml"
    issue = load_yaml(ipath)
    if issue is None:
        return _outcome(error=f"issue {slug} does not exist")
    if issue.get("status") == "published":
        return _outcome(error=f"issue {slug} is already published")
    ids = [i for s in issue.get("toc") or [] for i in s.get("items") or []]
    if not ids:
        return _outcome(error=f"issue {slug} has an empty table of contents")
    records = {}
    for sid in ids:
        rec = load_meta(sid, root)
        if rec is None:
            return _outcome(error=f"{sid} is in the table of contents but has no submission record")
        if rec.get("status") != "scheduled":
            return _outcome(error=f"{sid} is '{rec.get('status')}', not scheduled")
        records[sid] = rec
    start = _published_before(vol, root)
    numbers = {sid: f"e{start + i:04d}" for i, sid in enumerate(ids, start=1)}
    if apply:
        today = _today()
        issue["status"] = "published"
        issue["published"] = today
        dump_yaml(issue, ipath)
        for sid, rec in records.items():
            rec["publication"] = {**(rec.get("publication") or {}), "issue": slug, "pages": None,
                                  "published": today, "article_number": numbers[sid]}
            add_history(rec, "published", ctx["actor"], status="published")
            save_meta(sid, rec, root)
    status = "published" if meta["id"] in records else meta["status"]
    return _outcome(message=f"issue {slug} published with {len(ids)} article(s)", status=status, dispatch="publish")


SPECIAL = {
    "/assign-reviewer": h_assign_reviewer,
    "/review": h_review,
    "/resubmit": h_resubmit,
    "/approve-proof": h_approve_proof,
    "/build-galleys": h_build_galleys,
    "/budget-override": h_budget_override,
    "/schedule": h_schedule,
    "/publish-issue": h_publish_issue,
}


DECISION_WORDS = {"accept": "Accept", "accept-with-corrections": "Accept with corrections",
                  "revise": "Revise and resubmit", "reject": "Reject"}
DECISIONS_CMDS = ("/reject", "/accept", "/revise", "/accept-with-corrections")
RECOMMENDATION_WORDS = {"accept": "accept", "minor_revisions": "minor revisions",
                        "major_revisions": "major revisions", "reject": "reject"}
COMMENT_LIMIT = 60000  # GitHub caps a comment at 65,536 characters


def _review_block(n, r):
    if r.get("kind") == "human":
        who = f"Reviewer {n} (human)"
    else:
        who = f"Reviewer {n} (AI-generated by {r.get('model') or r.get('reviewer')})"
    out = [f"### {who}", "",
           f"**Recommendation:** {RECOMMENDATION_WORDS.get(r.get('recommendation'), r.get('recommendation'))}. "
           + "**Scores (1–10):** " + ", ".join(f"{k} {r[k]}" for k in
                                              ("originality", "soundness", "clarity", "significance") if k in r) + ".",
           "", r.get("summary", "").strip(), ""]
    for key, head in (("strengths", "Strengths"), ("weaknesses", "Weaknesses"),
                      ("suspect_citations", "Citations to check")):
        if r.get(key):
            out += [f"**{head}**", ""] + [f"- {x}" for x in r[key]] + [""]
    return "\n".join(out)


DECISION_SENTENCES = {
    "accept": "I am pleased to accept your submission “{title}” ({id}) for publication.",
    "revise": "Your submission “{title}” ({id}) has been reviewed. I invite you to revise it and resubmit.",
    "accept-with-corrections": "I am glad to accept your submission “{title}” ({id}) once the corrections below "
                               "are made. I will check them myself; it will not go back to the referees.",
    "reject": "Your submission “{title}” ({id}) has been reviewed. I regret that I cannot accept it.",
}
SALUTATION_RE = re.compile(r"^\s*Dear\b[^\n]*\n+")
SIGNOFF_RE = re.compile(r"\n\s*(Sincerely|Best|Kind regards|Regards|Yours[^\n]*|With best wishes)[,.]?\s*\n.*\Z",
                        re.S | re.I)


def _strip_letter(text):
    """The AI editor's letter without its salutation and sign-off, which the human editor's letter supplies."""
    return SIGNOFF_RE.sub("", SALUTATION_RE.sub("", text.strip())).strip()


def _addressees(meta):
    authors = meta.get("authors") or []
    names = [a["name"] for a in authors if a.get("corresponding") and a.get("name")] \
        or [a["name"] for a in authors if a.get("name")]
    if not names:
        return "Author"
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def _signature(actor, root):
    roles = load_yaml(Path(root) / "config/roles.yml", {}) or {}
    name = (roles.get("names") or {}).get(actor) or f"@{actor}"
    sections = [x.get("user") for x in roles.get("section_editors") or [] if isinstance(x, dict)]
    title = "Editor" if actor in (roles.get("editors") or []) else \
        "Section Editor" if actor in sections else "Editor"
    journal = (load_yaml(Path(root) / "config/journal.yml", {}) or {}).get("title", "")
    return [name, f"{title}, {journal}" if journal else title]


def decision_letter(meta, cmd, note, actor, root=ROOT):
    """The letter the author receives for /accept, /revise or /reject, addressed to the corresponding
    author(s) and signed by the editor who decided: the decision, the editor's note, the AI editor's
    assessment, and every reviewer's report for the current round."""
    rnd = meta.get("round", 1)
    rdir = Path(root) / "reviews" / meta["id"] / f"round-{rnd}"
    decision = cmd.lstrip("/")
    lines = [f"## Decision on {meta['id']}, round {rnd}: {DECISION_WORDS[decision]}", "",
             f"Dear {_addressees(meta)},", "",
             DECISION_SENTENCES[decision].format(title=meta.get("title", ""), id=meta["id"]), ""]
    if note:
        lines += [note.strip(), ""]
    ai = {}
    if (rdir / "decision.json").exists():
        ai = json.loads((rdir / "decision.json").read_text(encoding="utf-8"))
    if ai.get("letter"):
        rec = ai.get("decision") or ai.get("ai_recommends")
        lines += [f"### AI editor's assessment (AI-generated by {ai.get('editor')}; recommended: {rec})", "",
                  _strip_letter(ai["letter"]), ""]
    if decision == "accept-with-corrections" and ai.get("corrections"):
        lines += ["### Corrections required", ""] + [f"- {c}" for c in ai["corrections"]] + [""]
    if decision in ("revise", "accept-with-corrections"):
        lines += ["To revise, post one comment on this issue that begins with `/resubmit` on its own line, with these "
                  "files attached: the revised manuscript as a Markdown file, your response to the reviewers "
                  f"as `response-v{rnd + 1}.md`, and any revised data. The author's guide (`docs/author-guide.md`) "
                  "explains the details.", ""]
    lines += ["Sincerely,", "", "  \n".join(_signature(actor, root)), "", f"*{_today()}*", ""]
    reviews = []
    if rdir.is_dir():
        for f in sorted(rdir.glob("*.json")):
            if f.name in ("decision.json", "human_decision.json"):
                continue
            r = json.loads(f.read_text(encoding="utf-8"))
            if "recommendation" in r and "summary" in r:
                reviews.append(r)
    reviews.sort(key=lambda r: (r.get("kind") == "human", r.get("reviewer", "")))
    if reviews:
        lines += ["## Reviewers' reports", ""]
        lines += [_review_block(i, r) for i, r in enumerate(reviews, 1)]
    else:
        lines += ["No reviewers' reports were recorded for this round.", ""]
    return "\n".join(lines).rstrip() + "\n"


def _transition(meta, cmd, rest, actor, new_status, root):
    event = cmd.lstrip("/")
    if rest and cmd in DECISIONS_CMDS:
        event += f": {rest[:200]}"
    add_history(meta, event, actor, status=new_status)
    if cmd in DECISIONS_CMDS:
        meta["human_decision"] = cmd.lstrip("/")
        meta["corrections_only"] = cmd == "/accept-with-corrections"
    save_meta(meta["id"], meta, root)


def _after_command(body):
    """Lines after the slash-command line: the editor's note to the author."""
    m = COMMAND_RE.search(body or "")
    return body[m.end():].strip() if m else ""


def run(actor, sid, body, apply=False, roles=None, root=ROOT):
    """Return (result dict, exit code). Pure apart from the files written when apply is true."""
    roles = roles if roles is not None else (load_yaml(root / "config/roles.yml", {}) or {})
    m = COMMAND_RE.search(body or "")
    if m and m.group(1) not in COMMANDS:
        near = difflib.get_close_matches(m.group(1), COMMANDS, n=1, cutoff=0.75)
        if near:  # a likely typo: reply, so the author is not left waiting for nothing
            return {"ok": False, "command": m.group(1), "message": f"unknown command {m.group(1)}; did you mean "
                    f"{near[0]}? Post a new comment that begins with {near[0]}.", "dispatch": None,
                    "status": None, "labels": []}, 1
    if not m or m.group(1) not in COMMANDS:
        return {"ok": False, "command": m.group(1) if m else None, "message": "no known command in comment",
                "dispatch": None, "status": None, "labels": []}, 2
    cmd, rest = m.group(1), m.group(2).strip()
    need, states, new_status, dispatch = COMMANDS[cmd]

    meta = load_meta(sid, root)

    def refuse(msg):
        status = meta["status"] if meta else None
        return {"ok": False, "command": cmd, "message": msg, "dispatch": None, "status": status,
                "labels": labels_for(meta, status) if meta else []}, 1

    if meta is None:
        return refuse(f"no submission record for {sid}")
    if not has_role(need, actor, meta, roles):
        return refuse(f"@{actor} lacks the {need.replace('_', ' ')} role for {cmd}")
    if meta["status"] not in states:
        return refuse(f"{cmd} is not allowed in state '{meta['status']}'")

    handler = SPECIAL.get(cmd)
    if handler:
        out = handler({"meta": meta, "actor": actor, "rest": rest, "apply": apply, "roles": roles,
                       "root": root, "body": body or ""})
        if out["error"]:
            return refuse(out["error"])
        status = out["status"] or meta["status"]
        dispatch = out["dispatch"] or dispatch
        message = out["message"] or f"{cmd} accepted for {sid} by @{actor}"
        if apply and cmd in ("/publish-issue",):
            meta = load_meta(sid, root)  # the handler may have changed this record
    else:
        message = f"{cmd} accepted for {sid} by @{actor}"
        if cmd in DECISIONS_CMDS:
            note = "\n".join(x for x in [rest, _after_command(body)] if x.strip())
            message = decision_letter(meta, cmd, note, actor, root)
            if len(message) > COMMENT_LIMIT:
                message = message[:COMMENT_LIMIT] + "\n\n*(Truncated; the full letter is in the review record.)*\n"
            if apply:
                rdir = Path(root) / "reviews" / sid / f"round-{meta.get('round', 1)}"
                rdir.mkdir(parents=True, exist_ok=True)
                (rdir / "decision-letter.md").write_text(message, encoding="utf-8")
                (rdir / "human_decision.json").write_text(json.dumps(
                    {"decision": cmd.lstrip("/"), "editor": actor, "date": _today(), "note": note,
                     "round": meta.get("round", 1)}, indent=2) + "\n", encoding="utf-8")
        if apply:
            _transition(meta, cmd, rest, actor, new_status, root)
        status = new_status or meta["status"]
    return {"ok": True, "command": cmd, "message": message, "dispatch": dispatch, "status": status,
            "labels": labels_for(meta, status)}, 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--actor", required=True)
    ap.add_argument("--id", required=True)
    ap.add_argument("--body-file", required=True)
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args(argv)
    body = Path(a.body_file).read_text()
    result, code = run(a.actor, a.id, body, apply=a.apply)
    print(json.dumps(result, indent=2))
    return code


if __name__ == "__main__":
    sys.exit(main())
