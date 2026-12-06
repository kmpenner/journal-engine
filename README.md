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
