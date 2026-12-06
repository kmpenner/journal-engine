#!/usr/bin/env python3
"""Scaffold a new journal's editorial repo from template/.

  python new_journal.py DIR --abbrev DJRS --title "Digital Journal of Religious Studies" \
      --field "religious studies" --owner kmpenner [--citation author-date|notes] [--scripture] \
      [--prompts template/prompts_djrs]

Then: create the private editorial repo and the public Pages repo, set the secrets
(OPENROUTER_KEY or other provider keys, SITE_DEPLOY_KEY), and edit config/ and prompts/.
"""
import argparse
import shutil
from pathlib import Path

import yaml

ENGINE = Path(__file__).resolve().parent
TEMPLATE = ENGINE / "template"
CSL = {"notes": {"notes": "society-of-biblical-literature-fullnote-bibliography.csl",
                 "author-date": "society-of-biblical-literature-author-date.csl"},
       "author-date": {"author-date": "chicago-author-date.csl"}}


def slug(title):
    return "-".join(title.lower().split())


def scaffold(dest, abbrev, title, field, owner, citation="author-date", scripture=False, prompts=None):
    dest = Path(dest)
    if dest.exists() and any(dest.iterdir()):
        raise SystemExit(f"{dest} is not empty")
    dest.mkdir(parents=True, exist_ok=True)
    for name in ("config", "docs", "ISSUE_TEMPLATE"):
        if (TEMPLATE / name).exists():
            target = dest / (".github/ISSUE_TEMPLATE" if name == "ISSUE_TEMPLATE" else name)
            shutil.copytree(TEMPLATE / name, target)
    shutil.copytree(TEMPLATE / "workflows", dest / ".github/workflows")
    shutil.copy(TEMPLATE / "config.json", dest / "config.json")
    src = Path(prompts) if prompts else None
    if src and src.is_dir():
        shutil.copytree(src, dest / "prompts")
    a = abbrev.lower()
    public = slug(title)
    cfg_path = dest / "config/journal.yml"
    cfg = yaml.safe_load(cfg_path.read_text()) or {}
    cfg.update({
        "title": title, "abbrev": abbrev, "field": field,
        "features": {**(cfg.get("features") or {}), "scripture": bool(scripture)},
        "citation": {"label": "SBL" if citation == "notes" else "Chicago", "default": citation, "csl": CSL[citation]},
        "editorial_repo": f"{owner}/{a}-editorial", "public_repo": f"{owner}/{public}",
        "bot_name": f"{a}-bot", "base_url": f"https://{owner}.github.io/{public}/",
        "submit_url": f"https://github.com/{owner}/{a}-editorial/issues/new?template=submission.yml",
        "citation_style": "SBL Handbook of Style, 2nd ed. (CSL)" if citation == "notes"
                          else "Chicago Manual of Style, 18th ed., author-date (CSL)",
    })
    cfg_path.write_text(yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True))
    for d in ("submissions", "reviews", "issues", "published"):
        (dest / d).mkdir(exist_ok=True)
        (dest / d / ".gitkeep").touch()
    (dest / "README.md").write_text(
        f"# {title} — editorial repository\n\nRuns on [journal-engine](https://github.com/kmpenner/journal-engine). "
        "Journal settings are in `config/`; field prompts in `prompts/`.\n")
    return cfg


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dest")
    ap.add_argument("--abbrev", required=True)
    ap.add_argument("--title", required=True)
    ap.add_argument("--field", required=True)
    ap.add_argument("--owner", required=True)
    ap.add_argument("--citation", choices=["notes", "author-date"], default="author-date")
    ap.add_argument("--scripture", action="store_true")
    ap.add_argument("--prompts")
    a = ap.parse_args()
    cfg = scaffold(a.dest, a.abbrev, a.title, a.field, a.owner, a.citation, a.scripture, a.prompts)
    print(f"Created {a.dest}: {cfg['editorial_repo']} -> {cfg['public_repo']}")


if __name__ == "__main__":
    main()
