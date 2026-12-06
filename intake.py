#!/usr/bin/env python3
"""Intake checks for a submission (SPEC §5.1, §5.4, §11.1 points 3, 5 and 7). Makes no LLM calls.

Usage:
  intake.py check submissions/<id> [--apply] [--check-orcid] [--account-created YYYY-MM-DD]
      Validate meta.yml and manuscript.md. With --apply, write the resulting state to meta.yml.
  intake.py from-issue --issue N --author LOGIN --body-file FILE [--manuscript-file FILE]
                       [--account-created YYYY-MM-DD] [--check-orcid]
      Create submissions/<year>-<NNNN>/ from an issue form body, then run check --apply.

Exit codes: 0 passed, 1 failed (state needs-info or spam), 2 usage error.
The network is used only with --check-orcid (GET pub.orcid.org). Tests never enable it.
"""
import argparse
import datetime
import json
import re
import sys
import unicodedata
import urllib.error
import urllib.request
from pathlib import Path

from records import (ROOT, REQUIRED_META, add_history, dump_yaml, load_yaml, save_meta,
                     submission_dir, all_submission_ids, load_meta, _Loader)

ORCID_RE = re.compile(r"^\d{4}-\d{4}-\d{4}-\d{3}[\dX]$")
TERMINAL = {"published", "rejected", "desk-rejected", "withdrawn", "spam"}
DECLARATIONS = ["originality", "not under review elsewhere", "licence agreement", "AI policy"]
PLACEHOLDERS = ["[insert", "lorem ipsum", "todo:", "[title]", "[author]", "replace this text"]
# Issue form field labels (must match .github/ISSUE_TEMPLATE/submission.yml) -> meta keys.
FORM_KEYS = {"Title": "title", "Section": "section", "Abstract": "abstract", "Keywords": "keywords",
             "Authors": "authors", "Submitter ORCID iD": "submitter_orcid", "AI disclosure": "ai_disclosure",
             "Manuscript": "manuscript", "Declarations": "declarations"}


# ---------------------------------------------------------------- ORCID (ISO 7064 MOD 11-2)

def orcid_normalise(s):
    s = (s or "").strip()
    s = re.sub(r"^https?://(sandbox\.)?orcid\.org/", "", s)
    return s.upper()


def orcid_checksum_ok(orcid):
    """ORCID iD check digit (ISO 7064 MOD 11-2). Accepts the bare 16-character form with hyphens."""
    orcid = orcid_normalise(orcid)
    if not ORCID_RE.match(orcid):
        return False
    digits = orcid.replace("-", "")
    total = 0
    for c in digits[:-1]:
        total = (total + int(c)) * 2
    check = (12 - total % 11) % 11
    expected = "X" if check == 10 else str(check)
    return digits[-1] == expected


def orcid_exists(orcid, timeout=10):
    """Confirm the iD resolves on the public ORCID API. Network use: only when --check-orcid is given."""
    req = urllib.request.Request(f"https://pub.orcid.org/v3.0/{orcid_normalise(orcid)}/record",
                                 headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status == 200
    except (urllib.error.URLError, OSError):
        return False


# ---------------------------------------------------------------- text helpers

def words(text):
    return re.findall(r"\w+", unicodedata.normalize("NFC", text))


UNCOUNTED = re.compile(r"(bibliography|references|works cited|appendix)\b", re.I)


def counted_text(manuscript):
    """The manuscript without its bibliography and appendices, which word limits do not include."""
    out, skip = [], None
    for line in manuscript.splitlines():
        m = re.match(r"^(#{1,6})\s+(.*)", line)
        if m:
            level = len(m.group(1))
            if skip is not None and level <= skip:
                skip = None
            if skip is None and UNCOUNTED.match(m.group(2).strip()):
                skip = level
        if skip is None:
            out.append(line)
    return "\n".join(out)


def shingles(text, n=5):
    w = [x.lower() for x in words(text)]
    return {tuple(w[i:i + n]) for i in range(max(0, len(w) - n + 1))}


def jaccard(a, b):
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def url_count(text):
    return len(re.findall(r"https?://\S+", text))


# ---------------------------------------------------------------- checks

def check(meta, manuscript, *, others=(), config=None, roles=None, sections=None, check_orcid=False,
          orcid_lookup=None, account_created=None, today=None):
    """Return {'state', 'errors', 'warnings'}. `others` is a list of (meta, manuscript) for earlier submissions."""
    cfg = config or load_yaml(ROOT / "config/journal.yml", {})
    lim = cfg["limits"]
    roles = roles if roles is not None else load_yaml(ROOT / "config/roles.yml", {})
    sections = sections if sections is not None else load_yaml(ROOT / "config/sections.yml", [])
    today = today or datetime.date.today()
    errors, warnings, spam = [], [], False
    sid = meta.get("id", "?")

    for k in REQUIRED_META:
        if meta.get(k) in (None, "", []):
            errors.append(f"missing required field: {k}")
    authors = meta.get("authors") or []
    if not all(isinstance(a, dict) and a.get("name") for a in authors):
        errors.append("every author needs a name")
    if not any(a.get("kind") == "ai" for a in authors) and not any(a.get("kind") == "human" for a in authors):
        errors.append("authors must have kind: ai or human")
    if not meta.get("ai_disclosure"):
        errors.append("AI disclosure is required")
    orcid = meta.get("submitter_orcid")
    if orcid and not orcid_checksum_ok(orcid):
        errors.append(f"submitter ORCID iD is not valid (checksum or format): {orcid}")
    elif check_orcid and orcid:
        ok = (orcid_lookup or orcid_exists)(orcid)
        if not ok:
            errors.append(f"submitter ORCID iD does not resolve on pub.orcid.org: {orcid}")
    sec = next((s for s in sections if s.get("id") == meta.get("section")), None)
    if not sec:
        errors.append(f"unknown section: {meta.get('section')}")

    abstract = meta.get("abstract") or ""
    if len(abstract) < 40:
        errors.append("abstract is missing or too short")
    if not manuscript.strip():
        errors.append("manuscript is empty")
    size = len(manuscript.encode("utf-8"))
    if size > lim["max_manuscript_bytes"]:
        errors.append(f"manuscript is {size} bytes; the limit is {lim['max_manuscript_bytes']}")
    if re.search(r"^#{1,4}\s*(bibliography|references|works cited)\b", manuscript, re.I | re.M) is None:
        errors.append("no Bibliography or References section")
    low = manuscript.lower()
    if any(p in low for p in PLACEHOLDERS):
        errors.append("manuscript still contains template placeholder text")
    n = len(words(counted_text(manuscript)))
    if sec:
        if n < sec.get("min_words", 0):
            errors.append(f"{n} words; {sec['id']} needs at least {sec['min_words']}")
        if n > sec.get("max_words", 10**9):
            errors.append(f"{n} words; {sec['id']} allows at most {sec['max_words']}")

    # Duplicate detection: shingle Jaccard similarity against earlier submissions (SPEC §11.1 point 5).
    mine = shingles(manuscript)
    for om, otext in others:
        if om.get("id") == sid:
            continue
        sim = jaccard(mine, shingles(otext))
        if sim > lim["duplicate_similarity"] and is_resubmission(meta, om):
            warnings.append(f"resubmission of {om.get('id')} ({om.get('status')}), similarity {sim:.2f}")
        elif sim > lim["duplicate_similarity"]:
            errors.append(f"more than {int(lim['duplicate_similarity'] * 100)}% identical to {om.get('id')} "
                          f"(similarity {sim:.2f})")

    # Link-spam heuristic: many external URLs relative to length, and nothing scholarly around them.
    urls = url_count(manuscript)
    if urls >= 10 and urls * 100 / max(n, 1) >= 2.0:
        spam = True
        errors.append(f"link spam heuristic: {urls} URLs in {n} words")

    # Per-submitter and per-ORCID limits (SPEC §11.1 point 3). Counts exclude this submission.
    gh = meta.get("submitter_github")
    same = [om for om, _ in others if om.get("id") != sid and (
        (gh and om.get("submitter_github") == gh) or (orcid and om.get("submitter_orcid") == orcid))]
    open_n = sum(1 for om in same if om.get("status") not in TERMINAL)
    recent_n = sum(1 for om in same if om.get("received") and
                   (today - datetime.date.fromisoformat(str(om["received"]))).days < lim["new_submission_window_days"])
    exempt = gh and gh in set((roles.get("editors") or []) + (roles.get("trusted_submitters") or []))
    if exempt:
        open_n = recent_n = 0
    if open_n >= lim["max_open_submissions_per_account"]:
        errors.append(f"account has {open_n} open submissions (limit {lim['max_open_submissions_per_account']})")
    if recent_n >= lim["max_new_submissions_per_account"]:
        errors.append(f"account submitted within {lim['new_submission_window_days']} days (limit "
                      f"{lim['max_new_submissions_per_account']} per window)")

    if account_created:
        age = (today - datetime.date.fromisoformat(account_created)).days
        if age < lim["new_account_days"]:
            warnings.append(f"new-account: GitHub account is {age} days old; triage cannot be skipped")

    state = "spam" if spam else ("needs-info" if errors else "submitted")
    return {"state": state, "errors": errors, "warnings": warnings}


def is_resubmission(meta, other):
    """Same submitter, and the earlier submission is closed without publication."""
    same = (meta.get("submitter_github") and meta.get("submitter_github") == other.get("submitter_github")) or \
           (meta.get("submitter_orcid") and meta.get("submitter_orcid") == other.get("submitter_orcid"))
    return bool(same) and other.get("status") in {"rejected", "desk-rejected", "withdrawn"}


def load_others(exclude=None):
    out = []
    for sid in all_submission_ids():
        if sid == exclude:
            continue
        m = load_meta(sid)
        p = submission_dir(sid) / "manuscript.md"
        out.append((m, p.read_text() if p.exists() else ""))
    return out


def apply(sid, result, by="intake.py"):
    meta = load_meta(sid)
    event = {"spam": "spam-detected", "needs-info": "intake-failed"}.get(result["state"], "intake-passed")
    add_history(meta, event, by, status=result["state"])
    meta["intake_errors"] = result["errors"]
    save_meta(sid, meta)
    return meta


# ---------------------------------------------------------------- issue form

def parse_issue_form(body):
    """GitHub issue forms render as '### Label' followed by the value. Returns {label: value}.
    A '### ' line whose text is not a form label (a subheading in a pasted manuscript) stays in the
    value of the field it appears in."""
    labels = FORM_LABELS
    fields, current = {}, None
    for part in re.split(r"^### ", body, flags=re.M)[1:]:
        label, _, value = part.partition("\n")
        label = label.strip()
        if label in labels or current is None:
            current = label
            fields[label] = value.strip()
        else:
            fields[current] = (fields[current] + "\n\n### " + label + "\n" + value).strip()
    return fields


FORM_LABELS = {"Title", "Section", "Abstract", "Keywords", "Authors", "Submitter ORCID iD", "AI disclosure",
               "Manuscript", "Declarations", "Citation style", "Response to reviewers"}


def meta_from_form(fields, sid, issue_number, author, issue_title=None):
    def val(label):
        v = fields.get(label, "")
        return None if not v or v == "_No response_" else v

    authors = load_yaml_text(val("Authors") or "[]")
    keywords = [k.strip() for k in (val("Keywords") or "").split(",") if k.strip()]
    decl = fields.get("Declarations", "")
    manuscript = val("Manuscript") or ""
    manuscript = re.sub(r"^```\w*\n|```$", "", manuscript.strip())
    meta = {"id": sid, "issue_number": issue_number, "title": val("Title") or title_from_issue(issue_title), "subtitle": None,
            "section": (val("Section") or "articles").lower().split()[0],
            "language": "en", "abstract": val("Abstract"), "keywords": keywords,
            "authors": authors if isinstance(authors, list) else [],
            "submitter_github": author, "submitter_orcid": orcid_normalise(val("Submitter ORCID iD") or ""),
            "ai_disclosure": val("AI disclosure"), "competing_interests": "none", "funding": None,
            "status": "submitted", "round": 1, "assigned_reviewers": [], "history": [],
            "doi": None, "licence": "CC-BY-4.0", "received": datetime.date.today().isoformat(),
            "declarations_checked": len(re.findall(r"- \[x\]", decl, re.I)) >= len(DECLARATIONS)}
    return meta, manuscript


def title_from_issue(t):
    """The issue's own title, without the '[Submission]' prefix the form pre-fills."""
    t = re.sub(r"^\s*\[submission\]\s*", "", t or "", flags=re.I).strip()
    return t or None


def load_yaml_text(text):
    import yaml
    return yaml.load(text, Loader=_Loader)


# ---------------------------------------------------------------- commands

def cmd_check(a):
    sdir = Path(a.dir)
    sid = sdir.name
    meta = load_yaml(sdir / "meta.yml")
    if not meta:
        print("no meta.yml", file=sys.stderr)
        return 2
    manuscript = (sdir / "manuscript.md").read_text() if (sdir / "manuscript.md").exists() else ""
    res = check(meta, manuscript, others=load_others(exclude=sid), check_orcid=a.check_orcid,
                account_created=a.account_created)
    if a.apply:
        apply(sid, res)
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0 if res["state"] == "submitted" else 1


def cmd_from_issue(a):
    body = Path(a.body_file).read_text()
    fields = parse_issue_form(body)
    sid = f"{datetime.date.today().year}-{a.issue:04d}"
    meta, manuscript = meta_from_form(fields, sid, a.issue, a.author, a.title)
    if a.manuscript_file:
        manuscript = Path(a.manuscript_file).read_text()
    sdir = submission_dir(sid)
    sdir.mkdir(parents=True, exist_ok=True)
    dump_yaml(meta, sdir / "meta.yml")
    (sdir / "manuscript.md").write_text(manuscript)
    res = check(meta, manuscript, others=load_others(exclude=sid), check_orcid=a.check_orcid,
                account_created=a.account_created)
    if not meta["declarations_checked"]:
        res["errors"].append("all four declarations must be checked")
        res["state"] = "needs-info" if res["state"] == "submitted" else res["state"]
    apply(sid, res)  # intake writes the state back to meta.yml
    print(json.dumps({"id": sid, **res}, indent=2, ensure_ascii=False))
    return 0 if res["state"] == "submitted" else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("check")
    p.add_argument("dir"); p.add_argument("--apply", action="store_true")
    p.add_argument("--check-orcid", action="store_true"); p.add_argument("--account-created")
    p = sub.add_parser("from-issue")
    p.add_argument("--issue", type=int, required=True); p.add_argument("--author", required=True)
    p.add_argument("--body-file", required=True); p.add_argument("--manuscript-file")
    p.add_argument("--title", help="issue title; used when the form has no Title field")
    p.add_argument("--check-orcid", action="store_true"); p.add_argument("--account-created")
    a = ap.parse_args(argv)
    if a.cmd == "check":
        return cmd_check(a)
    return cmd_from_issue(a)


if __name__ == "__main__":
    sys.exit(main())
