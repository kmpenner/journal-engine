# Journal of Digital Biblical Studies (editorial repository)

This repository holds the editorial workflow and the static site source for JDBS. Public site: https://kmpenner.github.io/journal-of-digital-biblical-studies/. The specification is in `SPEC.md`.

## Layout

- `config/` journal, roles, sections and policies (`config/policies/*.md`).
- `submissions/<year>-<NNNN>/` one directory per submission: `meta.yml`, `manuscript.md`.
- `reviews/<id>/` `screen.json`, and `round-<n>/` with referee reports, `decision.json` and `letter.md`.
- `published/`, `rejected/` terminal records.
- `config.json` model names, monthly budget, per-call estimates. `usage.json` is the append-only spend ledger.
- `prompts/` system prompts for the screener, reviewers and editor.
- `templates/`, `static/` site templates and CSS. `examples/` fictional sample data for `build.py --sample`.
- `production/<id>/` galleys (`article.html`, `article.pdf`, `article.jats.xml`, `proof-approved.yml`); corrections go in `v2/`, `v3/`.
- `issues/<vol>-<no>.yml` issue records with the table of contents.
- Code: `build.py` (site), `discovery.py` (search, passages, citation exports, OAI), `scripture.py` (reference parsing, Unicode folding), `commands.py` (slash commands), `reminders.py` (overdue referees), `production.py` (galleys), `checks.py` (integrity report), `crossref.py` and `doaj.py` (indexing XML), `intake.py`, `journal.py`, `records.py`.

## Setup

    python3 -m venv .venv && . .venv/bin/activate
    pip install -r requirements.txt
    pip install -r requirements-llm.txt   # only for journal.py screen/review/decide

## Site

    python3 build.py                 # published articles only, writes _site/
    python3 build.py --sample        # also renders the fictional examples/ articles
    python3 build.py --out DIR       # custom output directory

Publishing is done by `build.py` (in the `build` workflow), not by `journal.py`. The site also contains `/search/` (MiniSearch from jsDelivr, diacritics folded), `/passages/<book>/`, `/atom.xml`, `/robots.txt`, `/export/` (BibTeX, RIS, CSL-JSON), `/api/issues.json`, `/oai/` (static OAI-PMH with `oai_dc`) and `/dashboard/` (read-only, GitHub API in the browser).

## Galleys and production

    python3 production.py 2026-0007              # HTML, PDF (lualatex) and JATS from production/<id>/article.md

Needs `pandoc` (run with `--sandbox`). PDF needs `lualatex` plus fonts; when LaTeX fails the reason is recorded in the output and the other galleys are still written. Exit 0 when built, 2 when `article.md` is missing.

## Reminders

    python3 reminders.py [--apply] [--today YYYY-MM-DD]

Lists human referees whose review is overdue (`due` in `assigned_reviewers`, or the assignment date) and, with `--apply`, moves submissions past `review_timeout_days` to decision-pending. The `reminders` workflow posts a comment on each issue.

## Integrity checks

    python3 checks.py 2026-0007 [--online] [--out PATH]

Offline by default: Unicode NFC, scripture references checked against the chapter and verse table in `scripture.py` (complete chapter counts; verse counts only for the books listed there), Hebrew and Greek token counts, DOIs found in the text. Writes `checks.md` beside the manuscript. `--online` also looks up DOIs at Crossref; the tests never use it. Lexicon checks are not implemented (`LEXICON_HOOKS` is the TODO hook).

## Deposits (Crossref and DOAJ)

    python3 crossref.py 1-1 [--out DIR] [--deposit]   # Crossref 5.3.1 deposit XML for an issue
    python3 doaj.py 1-1 [--out DIR]                    # DOAJ article records XML

XML goes to `_deposits/` by default and nothing is sent unless `--deposit` is given together with `CROSSREF_LOGIN_ID` and `CROSSREF_LOGIN_PASSWORD`. Articles need a DOI (their own, or `doi_prefix` in `config/journal.yml` to form `10.xxxx/jdbs.<year>.<seq>`). The DOAJ schema was written without network access and must be checked against DOAJ's current documentation before the first upload.

## Intake

    python3 intake.py check submissions/2026-0007 [--apply] [--check-orcid] [--account-created YYYY-MM-DD]
    python3 intake.py from-issue --issue 7 --author LOGIN --body-file body.md [--manuscript-file f.md]

Checks ORCID iD (ISO 7064 MOD 11-2; `--check-orcid` also queries pub.orcid.org), required fields, word limits, declarations, duplicate similarity, and link-spam heuristics. Makes no LLM calls. Exit 0 passed, 1 failed, 2 usage.

## Slash commands

    python3 commands.py --actor LOGIN --id 2026-0007 --body-file comment.md [--apply]

Roles come from `config/roles.yml`. Commands: `/triage-ok`, `/assign-reviewer`, `/assign-ai-reviewers`, `/review`, `/decide`, `/accept`, `/accept-with-corrections`, `/revise`, `/reject`, `/resubmit`, `/withdraw`, `/rescreen`, `/budget-override`, `/copyedit`, `/build-galleys`, `/approve-proof`, `/schedule`, `/publish-issue`. Each command checks role and state before any change. Output is JSON with `ok`, `command`, `message`, `dispatch`, `status` and `labels`. Exit 0 applied, 1 refused, 2 usage.

Authors: see `docs/author-guide.md`. Editors: see `docs/editor-manual.md`.

## AI review (journal.py)

    python3 journal.py screen 2026-0007            # Haiku desk screen
    python3 journal.py review 2026-0007 [--round N] # referees + editor, one round
    python3 journal.py decide 2026-0007 [--round N] # editor decision step
    python3 journal.py review-all
    python3 journal.py write --topic ... --model ... --submitter ... --orcid ...
    python3 journal.py budget                       # month-to-date spend

Every call is checked against `monthly_budget_usd` before it runs. A refusal exits 3 without calling a model. Exit codes: 0 success, 2 refused by a rule (for example, triage not passed or max rounds reached), 3 budget refusal. `review` and `write` spend money. Do not run them without intending to.

Disagreement between referees with a score spread of 2 or more sets `needs_human_editor`. The AI editor's decision is final only when `features.ai_decisions_final` is true in `config/journal.yml`, and that is currently false.

## Tests

    python3 -m pytest -q

Tests never call `llm` or the network. Budget tests stub the subprocess call.

## Workflows

`.github/workflows/`: `intake.yml` (issue opened), `commands.yml` (issue comments), `review.yml` (the only workflow holding LLM keys), `production.yml` (galleys), `reminders.yml` (daily), `build.yml` (publishes `_site` to the public repository), `test.yml` (pytest on pull requests). These workflows are maintained outside this change set.

## Milestones (SPEC §13)

- [x] M1 Skeleton: `build.py` pages, meta tags, sitemap and feed.
- [x] M2 Intake and AI review: intake checks, screener, budget cap, per-round review records.
- [x] M3 Commands and state machine: `commands.py` with roles and history; overdue referee reminders; decision-pending timeout.
- [x] M4 Production: Pandoc HTML, PDF and JATS galleys; SBL citation string. Not done: CSL file vendored, JATS journal metadata, Hebrew and Greek PDF fonts and bidi (PDF is skipped with a reason when LaTeX fails).
- [x] M5 Discovery: search index and page, passages, Atom, sitemap and robots, OAI static repository, BibTeX/RIS/CSL exports, API, retraction banner and versions list. Partial: the dashboard shows only the kanban and links (no timelines, statistics or κ); correction notes on version pages are not written; `/oai/` has no JATS records; the search page is not tested in a browser.
- [x] M6 Integrity checks: offline checks and Markdown report, `--online` opt-in DOI lookup. Not done: lexicon checks, LXX and NA28 versification tables.
- [x] M7 Indexing: Crossref and DOAJ XML generation, deposit behind `--deposit` and credentials. Not done: Zenodo archiving, Save Page Now, DOAJ schema check against live documentation, a real deposit and a first issue.


## Typography, citations, DOIs

- **Styles** live in `static/css/`: `tokens.css` (colours, type scale, measure; change the look here), `fonts.css`, `base.css`, `layout.css`, `components.css`, `article.css`, `print.css`.
- **Fonts** are vendored under the SIL Open Font License: Gentium Book Plus (Latin, polytonic Greek, transliteration) and Ezra SIL (pointed and cantillated Hebrew), in `fonts/` (TTF, for PDFs) and `static/fonts/` (WOFF2, for the web). A reader's locally installed SBL Hebrew or SBL Greek takes precedence. Authors need not mark up Hebrew: `latex/biblical-languages.lua` detects Hebrew, Aramaic and Syriac script and sets right-to-left direction and font in HTML and PDF.
- **Citations** use the SBL Handbook (2nd ed.) CSL styles in `csl/`: notes-bibliography by default; set `citation_style: author-date` in a submission's `meta.yml` for author-date.
- **DOIs and archiving**: after `/publish-issue`, `archive.yml` runs `zenodo.py deposit`, which creates one Zenodo record per article (galleys plus metadata), writes the DataCite DOI back to `meta.yml`, rebuilds the site and requests Wayback Machine snapshots. Needs the `ZENODO_TOKEN` secret (a zenodo.org personal token with `deposit:write` and `deposit:actions`). Run it once with the sandbox option first. `crossref.py` stays available if the journal later takes a Crossref prefix.
