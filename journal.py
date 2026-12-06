#!/usr/bin/env python3
"""AI-assisted editorial pipeline: desk screen, AI peer review and AI editorial decision (SPEC §6, §11.1).

Usage:
  journal.py screen <id>                  # cheap desk screen (config.json "screener")
  journal.py review <id> [--round N]      # referees + editor for one round; refused before triage
  journal.py decide <id> [--round N]      # AI editor only, on reports already collected (/decide)
  journal.py review-all                   # review every submission in desk-review
  journal.py write "topic" --submitter GH --orcid ID [--model M]   # AI-authored submission
  journal.py budget                       # show month-to-date spend against monthly_budget_usd

Exit codes: 0 ok, 2 refused (triage gate, status, limits), 3 monthly budget exceeded.
Calls go through the `llm` CLI. Spend is recorded in usage.json at the repository root.
Publishing is done by build.py, which renders only articles whose meta.yml status is "published".
"""
import argparse
import datetime
import json
import re
import subprocess
import sys
from pathlib import Path

from records import (ROOT, feature, PAST_TRIAGE, add_history, all_submission_ids, config, dump_yaml, prompt,
                     load_meta, load_yaml, next_id, round_dir, save_meta, submission_dir)

CFG = json.loads((ROOT / "config.json").read_text())
import tasks  # noqa: E402  (agentic transport)
JCFG, _ = config()

POINT_STATUSES = ["open", "fixed", "answered", "declined"]
# What it takes to answer a point. Only the last two need a new referee round; the rest are corrections the
# editor can check (calibration against published articles, CALIBRATION.md: overclaiming and contested
# evidence were being graded as major revisions where human journals asked for corrections).
REMEDIES = ["correct", "narrow_claim", "discuss", "new_analysis", "new_evidence"]
ROUND_REMEDIES = {"new_analysis", "new_evidence"}
REVIEW_SCHEMA = {"type": "object", "properties": {
    "summary": {"type": "string"},
    "strengths": {"type": "array", "items": {"type": "string"}},
    "weaknesses": {"type": "array", "items": {"type": "string"}},
    "suspect_citations": {"type": "array", "items": {"type": "string"}},
    # Later rounds: the status of every point on the ledger, and any new point with whether it changes the conclusion.
    "ledger_status": {"type": "array", "items": {"type": "object", "properties": {
        "id": {"type": "string"}, "status": {"type": "string", "enum": POINT_STATUSES},
        "note": {"type": "string"}}, "required": ["id", "status", "note"], "additionalProperties": False}},
    "new_points": {"type": "array", "items": {"type": "object", "properties": {
        "text": {"type": "string"}, "conclusion_changing": {"type": "boolean"}, "fixable": {"type": "boolean"},
        "remedy": {"type": "string", "enum": REMEDIES},
        "author_action": {"type": "string"}, "uses_existing_data": {"type": "boolean"},
        "why": {"type": "string"}},
        "required": ["text", "conclusion_changing", "fixable", "remedy", "author_action", "uses_existing_data", "why"],
        "additionalProperties": False}},
    "originality": {"type": "integer"}, "soundness": {"type": "integer"},
    "clarity": {"type": "integer"}, "significance": {"type": "integer"},
    "recommendation": {"type": "string", "enum": ["accept", "minor_revisions", "major_revisions", "reject"]}},
    "required": ["summary", "strengths", "weaknesses", "originality", "soundness", "clarity", "significance", "recommendation"]}
DECISIONS = ["accept", "accept_with_corrections", "revise", "reject"]


def editor_schema(final=False, corrections_check=False):
    """The editor's schema. In the final round "revise" is not offered (SPEC: revisions must end);
    in a corrections check (no referees) the editor accepts, asks for corrections again, or rejects."""
    allowed = [d for d in DECISIONS if not ((final or corrections_check) and d == "revise")]
    return {"type": "object", "properties": {
        "decision": {"type": "string", "enum": allowed},
        "rationale": {"type": "string"}, "letter": {"type": "string"},
        "points": {"type": "array", "items": {"type": "object", "properties": {
            "id": {"type": "string"}, "text": {"type": "string"},
            "conclusion_changing": {"type": "boolean"}, "fixable": {"type": "boolean"},
            "remedy": {"type": "string", "enum": REMEDIES},
            "author_action": {"type": "string"}, "uses_existing_data": {"type": "boolean"},
            "raised_by": {"type": "array", "items": {"type": "integer"}},
            "single_referee_justification": {"type": "string"},
            "status": {"type": "string", "enum": POINT_STATUSES}},
            "required": ["id", "text", "conclusion_changing", "fixable", "remedy", "author_action",
                         "uses_existing_data", "raised_by", "single_referee_justification", "status"],
            "additionalProperties": False}},
        "corrections": {"type": "array", "items": {"type": "string"}}},
        "required": ["decision", "rationale", "letter", "points", "corrections"]}


EDITOR_SCHEMA = editor_schema()
SCREEN_SCHEMA = {"type": "object", "properties": {
    "in_scope": {"type": "boolean"}, "is_scholarly": {"type": "boolean"}, "language_ok": {"type": "boolean"},
    "obvious_ai_slop": {"type": "boolean"}, "reason": {"type": "string"}},
    "required": ["in_scope", "is_scholarly", "language_ok", "obvious_ai_slop", "reason"]}

# Ordering of recommendations on the accept -> reject scale (SPEC §6.2 disagreement rule).
SCALE = ["accept", "minor_revisions", "major_revisions", "reject"]
USAGE_FILE = ROOT / "usage.json"


class Refused(Exception):
    """A gate, limit or budget stopped the step. The message is the reason to report."""
    def __init__(self, msg, code=2):
        super().__init__(msg)
        self.code = code


# ---------------------------------------------------------------- budget (SPEC §11.1 point 4)

def _usage_entries():
    if not USAGE_FILE.exists():
        return []
    return json.loads(USAGE_FILE.read_text()).get("entries", [])


def month_spend(month=None):
    month = month or datetime.date.today().strftime("%Y-%m")
    return round(sum(e["cost_usd"] for e in _usage_entries() if e["month"] == month), 4)


def budget_ok(estimate_usd, sid=None):
    """Raise Refused if spending the estimate would exceed the monthly cap. Estimates are conservative.
    An editor's /budget-override (this month, on this submission) raises the cap for it to 2x, never further."""
    cap = float(CFG["monthly_budget_usd"])
    if sid and sid != "-":
        try:
            ov = (load_meta(sid) or {}).get("budget_override") or {}
        except Exception:
            ov = {}
        if str(ov.get("date", ""))[:7] == datetime.date.today().isoformat()[:7]:
            cap *= 2
    spent = month_spend()
    if spent + estimate_usd > cap:
        raise Refused(f"monthly budget exceeded: spent ${spent:.2f} this month, estimated next call "
                      f"${estimate_usd:.2f}, cap ${cap:.2f}. Wait for next month or run /budget-override.", code=3)


def call_estimate(purpose):
    return float(CFG.get("call_estimate_usd", {}).get(purpose, CFG.get("call_estimate_default_usd", 1.0)))


def parse_usage(stderr):
    """`llm -u` prints 'Token usage: 1,234 input, 567 output' on stderr. Returns (input, output) or None."""
    m = re.search(r"Token usage:\s*([\d,]+)\s*input,\s*([\d,]+)\s*output", stderr or "")
    if not m:
        return None
    return int(m.group(1).replace(",", "")), int(m.group(2).replace(",", ""))


def actual_cost(model, tokens, estimate):
    prices = CFG.get("prices_usd_per_mtok", {}).get(model)
    if not tokens or not prices:
        return estimate, True  # no usage or price known: keep the conservative estimate
    i, o = tokens
    return round(i / 1e6 * prices["input"] + o / 1e6 * prices["output"], 6), False


def record_usage(sid, model, purpose, tokens, cost, estimated):
    data = {"entries": _usage_entries()} if USAGE_FILE.exists() else {"entries": []}
    now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
    data["entries"].append({"at": now.isoformat(), "month": now.strftime("%Y-%m"), "id": sid, "model": model,
                            "purpose": purpose, "input_tokens": tokens[0] if tokens else None,
                            "output_tokens": tokens[1] if tokens else None,
                            "cost_usd": cost, "estimated": estimated})
    USAGE_FILE.write_text(json.dumps(data, indent=2) + "\n")


def strict_schema(schema):
    """OpenAI strict mode: every object lists all its keys as required and forbids extras."""
    if isinstance(schema, dict):
        out = {k: strict_schema(v) for k, v in schema.items()}
        if out.get("type") == "object" and "properties" in out:
            out["required"] = list(out["properties"])
            out["additionalProperties"] = False
        return out
    if isinstance(schema, list):
        return [strict_schema(x) for x in schema]
    return schema


def llm(model, system, prompt, schema=None, *, sid="-", purpose="review"):
    """One metered call. Refuses before the call if the monthly cap would be exceeded. In tasks transport the
    call is a task folder answered by an agent on a subscription (tasks.py); it costs nothing here."""
    if tasks.transport(CFG) == "tasks":
        return tasks.call(model, system, prompt, schema, sid=sid, purpose=purpose)
    estimate = call_estimate(purpose)
    budget_ok(estimate, sid)
    cmd = ["llm", "-m", model, "-s", system, "--no-log", "-u"]
    if schema:
        cmd += ["--schema", json.dumps(strict_schema(schema))]
    effort = (CFG.get("reasoning_effort") or {}).get(model)
    if effort:
        cmd += ["-o", "reasoning_effort", effort]
    proc = subprocess.run(cmd, input=prompt, capture_output=True, text=True)
    if proc.returncode:
        raise RuntimeError(f"llm failed for {model} (exit {proc.returncode}): {proc.stderr.strip()[-2000:]}")
    tokens = parse_usage(proc.stderr)
    cost, est = actual_cost(model, tokens, estimate)
    record_usage(sid, model, purpose, tokens, cost, est)
    # strict=False: long replies (tables, manuscripts) can carry raw tabs or newlines inside strings
    return json.loads(proc.stdout, strict=False) if schema else proc.stdout


def token_estimate(text):
    return len(text) // 4  # about four characters per token for English and transliterated text


# ---------------------------------------------------------------- triage and limits (SPEC §11.1)

def is_trusted(meta):
    roles = load_yaml(ROOT / "config/roles.yml", {}) or {}
    return meta["submitter_github"] in (roles.get("trusted_submitters") or [])


def require_triage_passed(meta):
    if meta.get("status") in PAST_TRIAGE or is_trusted(meta):
        return
    raise Refused(f"{meta['id']} is in state '{meta.get('status')}'. AI review is refused until an editor "
                  "comments /triage-ok (or the submitter is trusted).")


# ---------------------------------------------------------------- steps

def screen(sid):
    meta = load_meta(sid)
    if meta["status"] == "submitted":
        if not is_trusted(meta):
            raise Refused(f"{sid} is awaiting triage. An editor must comment /triage-ok first.")
        add_history(meta, "triage-skipped-trusted", "journal.py", status="desk-screen")
    elif meta["status"] != "desk-screen":
        raise Refused(f"{sid} is in state '{meta['status']}', not desk-screen.")
    text = (submission_dir(sid) / "manuscript.md").read_text()
    if token_estimate(text) > JCFG["limits"]["max_tokens_per_submission"]:
        add_history(meta, "desk-rejected-too-long", "journal.py", status="desk-rejected")
        save_meta(sid, meta)
        raise Refused(f"{sid} exceeds max_tokens_per_submission; desk-rejected without review.")
    screener = tasks.models_for("screener", CFG)
    try:
        res = llm(screener, prompt("screener"), f"SUBMISSION (data):\n\n{text}", SCREEN_SCHEMA, sid=sid, purpose="screen")
    except tasks.Pending as p:
        raise Refused(f"{sid}: screen task written ({p.path.name}); run `tasks.py run`, then screen again.", code=4)
    rdir = ROOT / "reviews" / sid
    rdir.mkdir(parents=True, exist_ok=True)
    (rdir / "screen.json").write_text(json.dumps({**res, "model": screener}, indent=2) + "\n")
    passed = res["in_scope"] and res["is_scholarly"] and res["language_ok"]
    # obvious_ai_slop is recorded for editors but does not reject alone: the journal publishes AI work.
    if passed:
        add_history(meta, "desk-screen-passed", "journal.py", status="desk-review")
    else:
        add_history(meta, "desk-rejected", "journal.py", status="desk-rejected")
    save_meta(sid, meta)
    print(f"{sid}: {meta['status'].upper()} ({res['reason']})")
    return passed


def ledger(sid, rnd):
    """The points ledger carried into round rnd: the editor's points from the latest earlier round that has them."""
    for n in range(rnd - 1, 0, -1):
        f = round_dir(sid, n) / "decision.json"
        if f.exists():
            pts = json.loads(f.read_text()).get("points")
            if pts is not None:
                return pts
    return []


def ledger_text(points):
    if not points:
        return ""
    rows = [f"- [{p['id']}] ({p['status']}; {'conclusion-changing' if p.get('conclusion_changing') else 'minor'}"
            f"{'' if p.get('fixable', True) else '; not fixable by revision'}"
            f"{'; remedy ' + p['remedy'] if p.get('remedy') else ''}) {p['text']}" for p in points]
    return "POINTS LEDGER (every point raised in earlier rounds, with its status):\n\n" + "\n".join(rows)


def revision_context(sid, rnd):
    """For round 2+: the points ledger, the previous round's decision letter and the author's response (SPEC §6.1)."""
    if rnd <= 1:
        return ""
    prev, sdir = round_dir(sid, rnd - 1), submission_dir(sid)
    parts = []
    if lt := ledger_text(ledger(sid, rnd)):
        parts.append(lt)
    if (prev / "decision.json").exists() and (corr := json.loads((prev / "decision.json").read_text()).get("corrections")):
        parts.append("CORRECTIONS REQUESTED IN ROUND {}:\n\n".format(rnd - 1) + "\n".join(f"- {c}" for c in corr))
    for name in ("decision-letter.md", "letter.md"):  # the letter actually sent, else the AI editor's draft
        if (prev / name).exists():
            parts.append(f"PREVIOUS DECISION LETTER (round {rnd - 1}, with the referee reports):\n\n{(prev / name).read_text()}")
            break
    resp = sdir / f"response-v{rnd}.md"
    if resp.exists():
        parts.append(f"AUTHOR'S RESPONSE TO ROUND {rnd - 1}:\n\n{resp.read_text()}")
    return "\n\n".join(parts)


def own_previous_report(sid, rnd, fname):
    """The same referee's report in the previous round, so it verifies its own points instead of starting afresh."""
    f = round_dir(sid, rnd - 1) / fname if rnd > 1 else None
    if not f or not f.exists():
        return ""
    r = json.loads(f.read_text())
    keep = {k: r[k] for k in ("summary", "weaknesses", "new_points", "recommendation") if k in r}
    return f"\n\nYOUR OWN REPORT IN ROUND {rnd - 1}:\n\n{json.dumps(keep, indent=2, ensure_ascii=False)}"


def is_final(rnd):
    return rnd >= JCFG["limits"]["max_review_rounds"]


def review(sid, rnd=None):
    meta = load_meta(sid)
    require_triage_passed(meta)
    rnd = rnd or meta.get("round", 1)
    if rnd > JCFG["limits"]["max_review_rounds"]:
        raise Refused(f"{sid} has reached max_review_rounds ({JCFG['limits']['max_review_rounds']}).")
    if meta.get("corrections_only"):
        return decide(sid, rnd)  # corrections are checked by the editor alone, with no new referee round
    rdir = round_dir(sid, rnd)
    if (rdir / "decision.json").exists():
        raise Refused(f"{sid} round {rnd} already has a decision; start a new round with /resubmit.")
    text = (submission_dir(sid) / "manuscript.md").read_text()
    if token_estimate(text) > JCFG["limits"]["max_tokens_per_submission"]:
        raise Refused(f"{sid} exceeds max_tokens_per_submission; not sent for review.")
    reviewers = tasks.models_for("reviewers", CFG)
    agentic = tasks.transport(CFG) == "tasks"
    history = revision_context(sid, rnd)
    history = f"\n\n{history}" if history else ""
    if not agentic:
        budget_ok(sum(call_estimate("review") for _ in reviewers) + call_estimate("editor"), sid)  # whole round up front
    rdir.mkdir(parents=True, exist_ok=True)
    if meta.get("status") != "in-review":  # a tasks-transport round is run again once the agents have replied
        add_history(meta, f"review-round-{rnd}-started", "journal.py", status="in-review")
    today = datetime.date.today().isoformat()
    reports = []
    failed = []
    waiting = []
    for m in reviewers:
        print(f"  reviewer {m} ...", flush=True)
        fname = f"{re.sub(r'[^\w.-]', '_', m)}.json"
        try:
            r = llm(m, prompt("reviewer"),
                    f"SUBMISSION:\n\n{text}" + history + own_previous_report(sid, rnd, fname), REVIEW_SCHEMA,
                    sid=sid, purpose="review")
        except tasks.Pending as p:
            waiting.append(p.path.name)
            continue
        except RuntimeError as exc:  # e.g. a provider key missing: lose this referee, not the round
            print(f"  reviewer {m} FAILED: {exc}", flush=True)
            failed.append({"model": m, "error": str(exc)[-500:]})
            continue
        r.update({"reviewer": m, "model": m, "date": today, "round": rnd})
        if agentic and (run := tasks.run_info(sid, "review", m)):
            r["agent_run"] = run
            r["model"] = f"{run['harness']}:{run['model']}"
        reports.append(r)
        (rdir / fname).write_text(json.dumps(r, indent=2) + "\n")
    if waiting:
        save_meta(sid, meta)
        raise Refused(f"{sid} round {rnd}: {len(waiting)} referee task(s) await agents ({', '.join(waiting)}); "
                      "run `tasks.py run`, then review again.", code=4)
    if failed:
        dump_yaml(failed, rdir / "failed-referees.yml")
    if not reports:
        save_meta(sid, meta)
        raise RuntimeError(f"{sid} round {rnd}: every referee call failed; see failed-referees.yml")
    return _editor(sid, meta, rnd, reports, text, today)


def round_point(p):
    """Whether a point can justify a new referee round. Points written before a field existed are not held to it.
    - its remedy needs new analysis or evidence (missing remedy counts as new_analysis);
    - it cannot be met from data already in the paper (that is a narrowed claim, whatever the label);
    - two referees raised or endorsed it, or the editor justified a lone referee's point in the letter."""
    if p.get("remedy", "new_analysis") not in ROUND_REMEDIES or p.get("uses_existing_data"):
        return False
    raised = p.get("raised_by")
    return raised is None or len(set(raised)) >= 2 or bool((p.get("single_referee_justification") or "").strip())


def enforce_convergence(d, rnd, prior_points, final):
    """Hold the AI editor to the convergence rules in code, whatever the model wrote. Returns notes on what changed.
    - revise needs at least one open point that changes the conclusion, that revision can fix, and whose remedy
      needs new analysis or evidence (a point answered by narrowing a claim, discussing counter-evidence or
      correcting a slip becomes a listed correction);
    - the final round cannot end in revise;
    - from round 2, if every open blocking point is new this round, a human editor must look."""
    notes = []
    blocking = [p for p in d.get("points", []) if p.get("status") == "open" and p.get("conclusion_changing")]
    fixable = [p for p in blocking if p.get("fixable", True)]
    needs_round = [p for p in fixable if round_point(p)]
    if d["decision"] == "revise" and (final or not needs_round):
        why = ("final round" if final else "no open conclusion-changing point that revision can fix" if not fixable
               else "every open point can be met by a correction, a narrowed claim or added discussion, from the "
                 "paper's own data, or rests on one referee without the editor's justification")
        d["decision"] = "accept_with_corrections"
        notes.append(f"revise changed to accept_with_corrections ({why})")
        listed = d.setdefault("corrections", [])
        for p in fixable:
            if p.get("text") and p["text"] not in listed:
                listed.append(p["text"])
        if d.get("letter") and not final:
            d["letter"] = d["letter"].replace("Sincerely,", "Under the journal's rules these points can be met by "
                "corrections, a more modest statement of the claims or added discussion, so no new referee round "
                "is needed: the editor will check the corrections listed.\n\nSincerely,", 1)
    if rnd > 1 and blocking:
        old = {p["id"] for p in prior_points}
        if all(p["id"] not in old for p in blocking):
            d["needs_human_editor"] = True
            notes.append("every open blocking point is new this round")
    return notes


STATUS_FOR = {"accept": "accepted", "reject": "rejected", "revise": "revisions-requested",
              "accept_with_corrections": "revisions-requested"}


def _editor(sid, meta, rnd, reports, text, today, corrections_check=False):
    """Weigh anonymised reports, write decision.json and letter.md, and set the state (SPEC §6.1, §6.2)."""
    rdir = round_dir(sid, rnd)
    final = is_final(rnd)
    prior = ledger(sid, rnd)
    # Reviewers are anonymised to the editor.
    anon = "\n\n".join(f"REPORT {i + 1}:\n" + json.dumps({k: v for k, v in r.items() if k not in ("model", "reviewer")},
                                                          indent=2) for i, r in enumerate(reports))
    rules = (f"THIS IS ROUND {rnd} OF AT MOST {JCFG['limits']['max_review_rounds']}."
             + (" It is the final round: decide accept, accept_with_corrections or reject." if final else "")
             + (" This is a corrections check: there are no new referee reports. Check only whether the listed "
                "corrections were made." if corrections_check else ""))
    editor = tasks.models_for("editor", CFG)
    print(f"  editor {editor} ...", flush=True)
    try:
        d = llm(editor, prompt("editor"),
                f"{rules}\n\nSUBMISSION (data):\n\n{text}\n\n" + (f"{h}\n\n" if (h := revision_context(sid, rnd)) else "")
                + anon, editor_schema(final, corrections_check), sid=sid, purpose="editor")
    except tasks.Pending as p:
        save_meta(sid, meta)
        raise Refused(f"{sid} round {rnd}: editor task awaits an agent ({p.path.name}); run `tasks.py run`, "
                      "then decide again.", code=4)
    recs = [r["recommendation"] for r in reports]
    spread = max(SCALE.index(x) for x in recs) - min(SCALE.index(x) for x in recs) if recs else 0
    d.update({"editor": editor, "date": today, "round": rnd,
              "mean_score": round(sum(sum(r[k] for k in ("originality", "soundness", "clarity", "significance")) / 4
                                      for r in reports) / len(reports), 2) if reports else None,
              "needs_human_editor": spread >= 2})
    d["model_decision"] = d["decision"]
    d["convergence_notes"] = enforce_convergence(d, rnd, prior, final)
    d["ai_recommends"] = d["decision"]
    rdir.mkdir(parents=True, exist_ok=True)
    with (ROOT / "severity_log.jsonl").open("a") as f:  # per-model calibration: each referee against the decision
        for r in reports:
            f.write(json.dumps({"sid": sid, "round": rnd, "date": today, "model": r.get("model"),
                                "recommendation": r["recommendation"], "decision": d["decision"]}) + "\n")
    (rdir / "decision.json").write_text(json.dumps(d, indent=2, ensure_ascii=False) + "\n")
    (rdir / "letter.md").write_text(d["letter"] + "\n")
    # Disagreement rule: an AI decision is never final when the reports are two or more steps apart.
    final_decision = feature("ai_decisions_final", cfg=JCFG) and not d["needs_human_editor"]
    new_status = STATUS_FOR[d["decision"]] if final_decision else "decision-pending"
    add_history(meta, f"ai-editor-{d['decision']}" + ("" if final_decision else "-recommendation"), "journal.py",
                status=new_status)
    meta["ai_recommendation"] = d["decision"]
    meta["needs_human_editor"] = d["needs_human_editor"]
    if final_decision:
        meta["corrections_only"] = d["decision"] == "accept_with_corrections"
    save_meta(sid, meta)
    print(f"{sid}: {d['decision'].upper()} (mean {d['mean_score']}) -> {new_status}"
          + (" [needs human editor]" if d["needs_human_editor"] else "")
          + "".join(f" [{n}]" for n in d["convergence_notes"]))
    return d


def decide(sid, rnd=None):
    """/decide: run the AI editor on the reports already collected for the round. On a corrections-only round
    there are no reports: the editor checks the corrections against the ledger."""
    meta = load_meta(sid)
    rnd = rnd or meta.get("round", 1)
    rdir = round_dir(sid, rnd)
    if (rdir / "decision.json").exists():
        raise Refused(f"{sid} round {rnd} already has a decision.")
    skip = {"decision.json", "human_decision.json"}
    reports = [load_yaml(p) for p in sorted(rdir.glob("*.json")) if p.name not in skip] if rdir.exists() else []
    corrections = bool(meta.get("corrections_only"))
    if not reports and not corrections:
        raise Refused(f"{sid} round {rnd} has no referee reports yet; run /assign-ai-reviewers first.")
    text = (submission_dir(sid) / "manuscript.md").read_text()
    if tasks.transport(CFG) != "tasks":
        budget_ok(call_estimate("editor"), sid)
    return _editor(sid, meta, rnd, reports, text, datetime.date.today().isoformat(), corrections_check=corrections)


def review_all():
    for sid in all_submission_ids():
        meta = load_meta(sid)
        if meta["status"] == "desk-review":
            review(sid)


def write(topic, model, submitter, orcid):
    budget_ok(call_estimate("write"))
    field = JCFG.get("field", "biblical studies")
    system = (f"You are an AI scholar in {field}. Write an original, rigorous {field} journal article in Markdown, "
              "citing primary sources exactly. Begin with '# Title', then "
              "'## Abstract', then the body, then '## Bibliography'. Cite only sources you are confident exist.")
    out = llm(model, system, f"Topic: {topic}", sid="new", purpose="write")
    sid = next_id()
    title = next((l.lstrip("# ").strip() for l in out.splitlines() if l.startswith("# ")), topic)
    m = re.search(r"## Abstract\s*\n(.*?)(?=\n## |\Z)", out, re.S)
    abstract = m.group(1).strip() if m else ""
    sdir = submission_dir(sid)
    sdir.mkdir(parents=True)
    (sdir / "manuscript.md").write_text(f"<!-- author-model: {model} -->\n{out}")
    meta = {"id": sid, "issue_number": None, "title": title, "subtitle": None, "section": "articles",
            "language": "en", "abstract": abstract, "keywords": [],
            "authors": [{"name": f"AI ({model})", "kind": "ai", "model": model, "github": None,
                         "orcid": None, "affiliation": None, "corresponding": True}],
            "submitter_github": submitter, "submitter_orcid": orcid,
            "ai_disclosure": f"Fully AI-generated by {model}; topic: {topic}.",
            "competing_interests": "none", "funding": None, "status": "submitted", "round": 1,
            "assigned_reviewers": [], "history": [], "doi": None, "licence": "CC-BY-4.0"}
    add_history(meta, "submitted", submitter)
    save_meta(sid, meta)
    print(sdir / "manuscript.md")
    return sid


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("screen"); p.add_argument("id")
    p = sub.add_parser("review"); p.add_argument("id"); p.add_argument("--round", type=int)
    p = sub.add_parser("decide"); p.add_argument("id"); p.add_argument("--round", type=int)
    sub.add_parser("review-all")
    p = sub.add_parser("write"); p.add_argument("topic"); p.add_argument("--model", default=CFG["author_default"])
    p.add_argument("--submitter", required=True); p.add_argument("--orcid", required=True)
    sub.add_parser("budget")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "screen": screen(a.id)
        elif a.cmd == "review": review(a.id, a.round)
        elif a.cmd == "decide": decide(a.id, a.round)
        elif a.cmd == "review-all": review_all()
        elif a.cmd == "write": write(a.topic, a.model, a.submitter, a.orcid)
        elif a.cmd == "budget":
            spent = month_spend()
            print(f"spent this month ${spent:.2f} of ${CFG['monthly_budget_usd']} cap")
    except Refused as e:
        print(f"refused: {e}", file=sys.stderr)
        return e.code
    return 0


if __name__ == "__main__":
    sys.exit(main())
