# journal-engine

Shared code for AI-assisted, open-access scholarly journals run from GitHub repositories:
intake from issue forms, screening, AI referee rounds with convergence rules, editor decisions,
production (HTML, PDF, JATS), a static site on GitHub Pages, and deposits (Crossref, DOAJ, Zenodo, OAI-PMH).

Journals using it:
- Digital Journal of Biblical Studies (SBL notes, scripture checks on)
- Digital Journal of Religious Studies (Chicago author-date)

## How a journal uses the engine

Each journal has a private editorial repo with `config/`, `config.json` (models, providers, budget),
`prompts/` (field-specific screener, referee and editor prompts), submissions and reviews, and short
caller workflows that run this engine's reusable workflows at a tag:

```yaml
jobs:
  run:
    uses: kmpenner/journal-engine/.github/workflows/review.yml@v1
    secrets: inherit
    with: {engine_ref: v1, id: ..., step: ...}
```

The engine looks up templates, static files, CSL styles and prompts in the journal first and falls back
to its own. Each prompt is the journal's field prompt followed by the shared core in `prompts/core/`
(points ledger, statuses, convergence), so the decision rules are the same in every journal.

`config/journal.yml` holds `title`, `abbrev`, `field`, `editorial_repo`, `public_repo`, `bot_name`,
`features: {scripture: true|false}` and `citation: {label, default: notes|author-date, csl: {...}}`.

## Model providers

`config.json` `providers` names the `llm` plugins and OpenAI-compatible endpoints a journal uses, and the
repository secret that holds each key (e.g. a Google AI Studio key through `llm-gemini`). See `providers.py`.

## New journal

```bash
python new_journal.py ../xyz-editorial --abbrev XYZ --title "Digital Journal of ..." --field "..." --owner you
```

Then create the editorial repo (private) and the Pages repo (public), add the secrets (provider keys,
`SITE_DEPLOY_KEY`), and edit `config/` and `prompts/`.

## Tests

`python -m pytest -q` runs against a fixture journal in `tests/fixtures/journal`.

Licence: MIT. Fonts: SIL Open Font License (see `fonts/`).

## Running referees on subscriptions (agentic transport)

Set `"transport": "tasks"` in a journal's `config.json`, or `JOURNAL_TRANSPORT=tasks` for one run, and model
calls become task folders under `tasks/<id>/` instead of API calls. The prompts are byte-identical to the API
route, and replies pass through the same schema checks, convergence rules and decision code.

```
JOURNAL_ROOT=~/djbs-editorial JOURNAL_TRANSPORT=tasks python journal.py review 2026-0009   # writes tasks
JOURNAL_ROOT=~/djbs-editorial python tasks.py run --only 2026-0009                         # agents answer
JOURNAL_ROOT=~/djbs-editorial JOURNAL_TRANSPORT=tasks python journal.py review 2026-0009   # referees in; editor task
JOURNAL_ROOT=~/djbs-editorial python tasks.py run --only 2026-0009
JOURNAL_ROOT=~/djbs-editorial JOURNAL_TRANSPORT=tasks python journal.py review 2026-0009   # decision
```

`agents` in config.json names the agent for each role; `harnesses` maps an agent to a CLI and model
(defaults in `tasks.py`: `claude-opus`/`claude-sonnet` via Claude Code, `gemini` via Antigravity, `gpt` via
Codex). Each agent runs in an empty directory with no tools, and `run.json` records which harness and model
answered; the referee report carries it as `agent_run`. Check each subscription's terms for this use.

### Web submissions in tasks mode

When `/triage-ok` (or the screen) starts `review.yml` on a journal in tasks mode, the step stops with exit
code 4: the workflow commits `tasks/<id>/` with a `pending.json` marker, labels the issue `awaiting-agent`
and comments. On the editor's machine `scripts/agent_worker.sh` (a systemd user timer, every 20 minutes;
units in `scripts/systemd/`) pulls each editorial repo, answers the pending tasks, pushes the replies and
re-runs `review.yml` with `transport=tasks`, which ingests them; the referee round and the editor's decision
take two passes. Install:

```
cp scripts/systemd/journal-agent-worker.* ~/.config/systemd/user/ && systemctl --user enable --now journal-agent-worker.timer
```

Fallback: `stalled.yml` re-runs a step still `awaiting-agent` after `limits.agent_timeout_hours` (default
12) with `transport=api`, which needs the provider keys; without them the step reports the missing key.
