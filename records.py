"""Shared helpers for the submission record (SPEC §4.1) used by journal.py, intake.py and build.py."""
import datetime
import os
from pathlib import Path

import yaml

# ENGINE holds the shared code and assets (templates, static, fonts, latex, csl, default prompts).
# ROOT is the journal: its config, prompts, submissions, reviews, issues and usage.json.
# Workflows run from the journal checkout; JOURNAL_ROOT overrides the current directory.
ENGINE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("JOURNAL_ROOT") or Path.cwd()).resolve()


def asset(rel, root=None):
    """A journal's own copy of an asset (templates/x, csl/x, prompts/x) if it has one, else the engine's."""
    own = (root or ROOT) / rel
    return own if own.exists() else ENGINE / rel


def prompt(name, root=None):
    """Field prompt (journal override or engine default) followed by the shared core rules for that role.
    The core holds the points ledger, statuses and convergence rules, so they cannot drift between journals."""
    field = asset(f"prompts/{name}.md", root).read_text().strip()
    core = ENGINE / "prompts" / "core" / f"{name}.md"
    return field + ("\n\n" + core.read_text().strip() if core.exists() else "") + "\n"

# Workflow states (SPEC §6). "submitted" is the triage gate: no LLM call happens before it is passed.
STATES = ["submitted", "desk-screen", "desk-review", "in-review", "decision-pending",
          "revisions-requested", "accepted", "copyediting", "proofing", "scheduled", "published",
          "desk-rejected", "rejected", "withdrawn", "needs-info", "spam"]
# States that have passed triage, so AI review may run on them.
PAST_TRIAGE = {"desk-screen", "desk-review", "in-review", "decision-pending", "revisions-requested",
               "accepted", "copyediting", "proofing", "scheduled", "published"}
REQUIRED_META = ["id", "title", "section", "abstract", "keywords", "authors", "submitter_github",
                 "submitter_orcid", "ai_disclosure", "status"]


class _Loader(yaml.SafeLoader):
    """SafeLoader that keeps dates as ISO strings, so every reader sees the same types."""


_Loader.yaml_implicit_resolvers = {
    k: [(tag, rx) for tag, rx in v if tag != "tag:yaml.org,2002:timestamp"]
    for k, v in yaml.SafeLoader.yaml_implicit_resolvers.items()}


def load_yaml(path, default=None):
    path = Path(path)
    if not path.exists():
        return default
    return yaml.load(path.read_text(), Loader=_Loader) or default


def dump_yaml(data, path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True))


def journal_cfg(root=None):
    return load_yaml((root or ROOT) / "config/journal.yml", {}) or {}


def feature(name, root=None, cfg=None):
    """Feature flags in config/journal.yml. `scripture`: biblical reference checks, the
    biblical-book search facet and /passages/ pages (off unless a journal turns it on)."""
    cfg = cfg if cfg is not None else journal_cfg(root)
    return bool((cfg.get("features") or {}).get(name, False))


def abbr(cfg=None):
    """Lower-case journal abbreviation, used in DOIs, OAI identifiers and BibTeX keys."""
    cfg = cfg if cfg is not None else journal_cfg()
    return (cfg.get("abbrev") or "journal").lower()


def bot_name(cfg=None):
    cfg = cfg if cfg is not None else journal_cfg()
    return cfg.get("bot_name") or f"{(cfg.get('abbrev') or 'journal').lower()}-bot"


def config(root=ROOT):
    """config/journal.yml merged with the model settings from config.json."""
    return load_yaml(root / "config/journal.yml", {}), load_yaml(root / "config.json", {})


def submissions_root(root=ROOT):
    return root / "submissions"


def submission_dir(sid, root=ROOT):
    return submissions_root(root) / sid


def load_meta(sid, root=ROOT):
    return load_yaml(submission_dir(sid, root) / "meta.yml")


def save_meta(sid, meta, root=ROOT):
    dump_yaml(meta, submission_dir(sid, root) / "meta.yml")


def add_history(meta, event, by, status=None):
    """Append-only event log (SPEC §4.1). Optionally sets meta['status']."""
    meta.setdefault("history", []).append(
        {"date": datetime.date.today().isoformat(), "event": event, "by": by})
    if status:
        meta["status"] = status
    return meta


def all_submission_ids(root=ROOT):
    d = submissions_root(root)
    if not d.exists():
        return []
    return sorted(p.name for p in d.iterdir() if (p / "meta.yml").exists())


def next_id(root=ROOT, year=None):
    year = year or datetime.date.today().year
    nums = [int(i.split("-")[1]) for i in all_submission_ids(root) if i.startswith(f"{year}-")]
    return f"{year}-{(max(nums) + 1 if nums else 1):04d}"


def round_dir(sid, n, root=ROOT):
    return root / "reviews" / sid / f"round-{n}"
