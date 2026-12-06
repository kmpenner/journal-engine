#!/usr/bin/env python3
"""Integrity checks for a manuscript (SPEC §6, M6). Offline by default.

Usage:
  python checks.py <id>                       # reads submissions/<id>/manuscript.md, writes checks.md beside it
  python checks.py <id> --manuscript-file F   # check another file
  python checks.py <id> --online              # also look up DOIs at Crossref (network; never used in tests)
  python checks.py <id> --out PATH            # write the report elsewhere

Checks: Unicode normalization (NFC), scripture references against the bundled chapter and verse
table, Hebrew and Greek token counts, DOIs found in the text, and a TODO hook for lexicon checks.
Exit 0 when no problems were found, 1 when problems were found, 2 for bad input.
"""
import argparse
import json
import re
import sys
import unicodedata
import urllib.parse
import urllib.request
from pathlib import Path

import scripture
from records import ROOT

HEBREW_RE = re.compile(r"[֐-׿]+")
GREEK_RE = re.compile(r"[Ͱ-Ͽἀ-῿]+")
DOI_RE = re.compile(r"\b(10\.\d{4,9}/[^\s\]\)>,;\"']+)")
LEXICON_HOOKS = []  # TODO: lexicon lookup (BDB, HALOT, BDAG, LSJ) once a lexicon source is chosen; see SPEC §6.


def nfc_problems(text):
    """Lines that are not already in Unicode NFC (composed) form."""
    out = []
    for n, line in enumerate(text.splitlines(), 1):
        if unicodedata.normalize("NFC", line) != line:
            out.append({"line": n, "sample": line[:80]})
    return out


def scripture_problems(text):
    problems = []
    for ref in scripture.find_refs(text):
        problems.extend(scripture.validate_ref(ref))
    return problems


def script_tokens(text):
    heb = HEBREW_RE.findall(text)
    grk = GREEK_RE.findall(text)
    return {"hebrew_tokens": len(heb), "greek_tokens": len(grk),
            "hebrew_sample": heb[:5], "greek_sample": grk[:5]}


def dois(text):
    seen = []
    for m in DOI_RE.finditer(text):
        d = m.group(1).rstrip(".")
        if d not in seen:
            seen.append(d)
    return seen


def _user_agent():
    """Crossref's polite pool asks for a contact: the journal's configured `contact`, if any."""
    from records import journal_cfg
    contact = journal_cfg().get("contact")
    return "journal-engine-checks/0.2" + (f" (mailto:{contact})" if contact else "")


def crossref_lookup(doi, timeout=20):
    """Network call: returns the Crossref title for a DOI, or None. Only used with --online."""
    url = "https://api.crossref.org/works/" + urllib.parse.quote(doi, safe="/")
    req = urllib.request.Request(url, headers={"User-Agent": _user_agent()})
    with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 - fixed HTTPS host
        data = json.loads(r.read().decode("utf-8"))
    titles = (data.get("message") or {}).get("title") or []
    return titles[0] if titles else None


def run_checks(text, online=False, lookup=None, scripture_on=None):
    """Return a dict of findings. `lookup` replaces crossref_lookup in tests. Scripture references are
    checked only when the journal enables features.scripture (or scripture_on is passed)."""
    lookup = lookup or crossref_lookup
    if scripture_on is None:
        from records import feature
        scripture_on = feature("scripture")
    found = dois(text)
    doi_report = []
    for d in found:
        entry = {"doi": d, "resolved": None, "error": None}
        if online:
            try:
                entry["resolved"] = lookup(d) is not None
            except Exception as exc:  # network failure is reported, not fatal
                entry["error"] = str(exc)
        doi_report.append(entry)
    for hook in LEXICON_HOOKS:
        hook(text)
    res = {
        "nfc": nfc_problems(text),
        "scripture": scripture_problems(text) if scripture_on else [],
        "scripture_refs": len(scripture.find_refs(text)) if scripture_on else None,
        "scripts": script_tokens(text),
        "dois": doi_report,
        "online": bool(online),
    }
    res["problem_count"] = len(res["nfc"]) + len(res["scripture"]) + \
        sum(1 for d in doi_report if d["resolved"] is False or d["error"])
    return res


def render_report(sid, res):
    lines = [f"# Integrity checks: {sid}", "",
             f"Mode: {'online (DOIs looked up at Crossref)' if res['online'] else 'offline'}. "
             f"Problems: {res['problem_count']}.", ""]
    lines += ["## Unicode normalization", ""]
    if res["nfc"]:
        lines += [f"- line {p['line']} is not NFC: `{p['sample']}`" for p in res["nfc"]]
    else:
        lines.append("All lines are NFC.")
    if res["scripture_refs"] is not None:
        lines += ["", "## Scripture references", ""]
        lines.append(f"{res['scripture_refs']} reference(s) found.")
        lines += [f"- {p}" for p in res["scripture"]] or ["No impossible references found."]
    lines += ["", "## Hebrew and Greek", ""]
    sc = res["scripts"]
    lines.append(f"Hebrew tokens: {sc['hebrew_tokens']}. Greek tokens: {sc['greek_tokens']}.")
    lines.append("Lexicon checks: not yet implemented (TODO, SPEC §6).")
    lines += ["", "## DOIs", ""]
    if not res["dois"]:
        lines.append("No DOIs found.")
    for d in res["dois"]:
        state = "not checked (offline)" if d["resolved"] is None and not d["error"] else (
            f"error: {d['error']}" if d["error"] else ("resolves" if d["resolved"] else "does not resolve"))
        lines.append(f"- `{d['doi']}`: {state}")
    return "\n".join(lines) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("id")
    ap.add_argument("--manuscript-file")
    ap.add_argument("--online", action="store_true")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    src = Path(a.manuscript_file) if a.manuscript_file else ROOT / "submissions" / a.id / "manuscript.md"
    if not src.exists():
        print(f"no manuscript at {src}", file=sys.stderr)
        return 2
    text = src.read_text(encoding="utf-8")
    res = run_checks(text, online=a.online)
    out = Path(a.out) if a.out else src.with_name("checks.md")
    out.write_text(render_report(a.id, res), encoding="utf-8")
    print(json.dumps({"ok": res["problem_count"] == 0, "report": str(out), "problems": res["problem_count"]}))
    return 0 if res["problem_count"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
