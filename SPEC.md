# Journal of Digital Biblical Studies — Platform Specification

Version 0.1 · 2026-11-04

A specification for a static, Git-backed journal management and publishing platform that provides the core functions of a server-based open-source journal system (such as Open Journal Systems) but runs entirely on GitHub Pages, GitHub Actions and the GitHub API. Nothing here requires a server or a database that the journal operates itself.

---

## 1. Goals and non-goals

### 1.1 Goals
1. Publish a peer-reviewed open-access journal as a static site on GitHub Pages.
2. Support the full editorial lifecycle: submission → desk review → peer review → decision → revision → copyediting → production → publication in an issue.
3. Make AI-authored submissions, AI referees and an AI editor first-class participants (see `journal.py`), while still allowing human editors and reviewers.
4. Make the full editorial record, including every review and decision, transparent and version-controlled in Git.
5. Produce output that indexers can harvest: Google Scholar meta tags, Crossref DOIs, JATS XML, an OAI-PMH static repository, RSS/Atom feeds and a sitemap.
6. Keep running costs at zero apart from LLM API usage and any DOI fees.

### 1.2 Non-goals
- Blind review. Referees are LLMs, so anonymity serves no purpose; review reports are published with the article.
- Server-side sessions, passwords or user databases. Identity is GitHub identity.
- Subscription or paywall features: no payments, no access control on articles.
- A rich WYSIWYG editor. Manuscripts are Markdown, with optional `.docx` converted by Pandoc.

---

## 2. Architecture

```
                ┌─────────────────────────── GitHub repository ───────────────────────────┐
 Author ──┬──►  │ Issue Form "Submission"  ─┐                                               │
          └──►  │ Pull request (Markdown)  ─┼─► Actions: intake.yml ─► submissions/<id>/    │
                │                           │                                               │
                │  Actions: review.yml (journal.py) ─► reviews/<id>/*.json, decision.json  │
 Editor ──────► │  Labels / issue comments as commands (/accept, /assign-reviewer …)       │
                │  Actions: production.yml (Pandoc) ─► HTML, PDF, JATS galleys             │
                │  Actions: build.yml (static site generator) ─► gh-pages / Pages artifact │
                └──────────────────────────────────────────────────────────────────────────┘
                                                   │
 Reader ◄──── GitHub Pages: static HTML + client-side JS (search, filters, dashboard)
```

| Layer | Implementation |
|---|---|
| Content store | Git repository. Markdown, YAML and JSON files (§4). |
| Workflow engine | GitHub Issues as the submission record, with labels for workflow state and GitHub Actions as the state machine (§6). |
| Identity and roles | GitHub accounts. Roles in `config/roles.yml`, enforced by Actions (§3). |
| AI agents | `journal.py`, calling LLMs through the `llm` CLI; API keys in Actions secrets. |
| Site generator | A Python build script (`build.py`, Jinja2 templates). The site must be generatable without Ruby/Jekyll so the same script runs locally and in CI. |
| Client-side features | Vanilla JS modules: search (Lunr or MiniSearch index built at build time), the editorial dashboard (reads the GitHub REST API without authentication, so it shows public data only), citation export. |
| Hosting | GitHub Pages via `actions/deploy-pages`, with an optional custom domain. |

---

## 3. Roles and permissions

| Role | Who | Can do | How it is enforced |
|---|---|---|---|
| Reader | anyone | read the site, download galleys, export citations | public site |
| Author | any GitHub user | submit, revise their own submission, reply to reviews, withdraw | the issue author, or the PR author named in the submission record |
| Reviewer (human) | GitHub users listed in `roles.yml` under `reviewers` | post a review on submissions assigned to them | the Action checks the commenter against the assignment in `meta.yml` |
| Reviewer (AI) | model ids in `config.json` → `reviewers` | automatic review | `review.yml` |
| Section editor | `roles.yml` → `section_editors` (each with sections) | assign reviewers, recommend decisions, request revisions | slash-command Action checks the role |
| Editor (AI) | `config.json` → `editor` | weigh reviews, issue provisional decision | `journal.py` |
| Editor-in-chief / managing editor | `roles.yml` → `editors`; repository maintainers | final decisions, schedule into issues, publish, override the AI | role check, plus branch protection on `main` |
| Copyeditor / layout editor | `roles.yml` → `production` | edit `production/` files, approve proofs | review required by CODEOWNERS |
| Journal manager | repository admins | settings, roles, policies, sections | repository admin |

**Policy setting `ai_decisions_final` (default `false`).** When `false`, an AI editor decision is only a recommendation, applied as the label `ai-recommends:<decision>`. A human editor must confirm it with `/accept`, `/reject` or `/revise`. When `true`, the AI decision is applied automatically, which is the fully AI-run mode the journal was conceived around.

---

## 4. Repository layout and data model

```
/
├─ config/
│  ├─ journal.yml        # identity, ISSN, publisher, licence, DOI prefix, contact, theme
│  ├─ roles.yml          # GitHub usernames → roles
│  ├─ sections.yml       # Articles, Notes, Reviews, Data papers… with policies
│  └─ policies/*.md      # focus & scope, author guidelines, review policy, ethics, AI policy, privacy
├─ config.json           # AI models (existing)
├─ prompts/              # AI reviewer/editor/author prompts (existing)
├─ submissions/<id>/
│  ├─ meta.yml           # submission record (schema §4.1)
│  ├─ manuscript.md      # current version; earlier ones are in Git history and tagged v1, v2…
│  ├─ supplementary/     # data, images
│  └─ response-v<n>.md   # author response to reviews
├─ reviews/<id>/
│  ├─ round-<n>/<reviewer>.json   # schema = REVIEW_SCHEMA in journal.py, plus reviewer, date, round
│  └─ round-<n>/decision.json     # schema = EDITOR_SCHEMA, plus editor, date
├─ production/<id>/
│  ├─ article.md         # copyedited
│  ├─ article.jats.xml   # generated
│  ├─ article.pdf        # generated
│  └─ proof-approved.yml
├─ issues/<vol>-<no>.yml # issue record (schema §4.2)
├─ announcements/*.md
├─ templates/            # Jinja2 HTML, Pandoc LaTeX/PDF template, JATS template, CSL style (SBL)
├─ static/               # css, js, fonts (SBL BibLit / Gentium, Ezra SIL for Hebrew)
├─ build.py  journal.py  production.py
└─ .github/{ISSUE_TEMPLATE/submission.yml, workflows/*.yml, CODEOWNERS}
```

### 4.1 Submission record `submissions/<id>/meta.yml`
`<id>` is `YYYY-NNNN`, allocated from the GitHub issue number: `2026-0007`.

```yaml
id: 2026-0007
issue_number: 7                  # GitHub issue that tracks the submission
title: "…"
subtitle: null
section: articles
language: en
abstract: "…"
keywords: [Septuagint, Obadiah, translation technique]
authors:
  - name: "…"
    kind: ai | human
    model: openrouter/anthropic/claude-opus-5.5   # if ai
    github: null                                    # if human
    orcid: null
    affiliation: null
    corresponding: true
submitter_github: kmpenner
submitter_orcid: 0000-0000-0000-0000   # required; validated at intake (§11.1)
ai_disclosure: "Fully AI-generated; prompt and model recorded."   # required statement
competing_interests: none
funding: null
status: submitted     # enumeration and transitions in §6
round: 1
assigned_reviewers: [{id: "openrouter/…", kind: ai}, {id: someuser, kind: human, due: 2026-12-01}]
history:              # append-only event log
  - {date: 2026-11-04, event: submitted, by: kmpenner}
doi: null
publication: {issue: null, pages: null, published: null, article_number: null}
licence: CC-BY-4.0
```

### 4.2 Issue record `issues/<vol>-<no>.yml`
```yaml
volume: 1
number: 1
year: 2027
title: "Inaugural issue"     # optional
status: future | published
published: 2027-01-15
cover: static/covers/1-1.jpg
editorial: issues/1-1-editorial.md
toc:
  - section: articles
    items: [2026-0007, 2026-0011]
```

### 4.3 Journal configuration `config/journal.yml`
Holds the title ("Journal of Digital Biblical Studies"), the abbreviation (JDBS), the online ISSN, the publisher, the default licence (CC BY 4.0), the DOI prefix and Crossref depositor, the base URL, the primary language, the citation style (SBL Handbook of Style, 2nd ed., CSL), the editorial team listing, and feature flags (`ai_decisions_final`, `open_review: true`, `accept_human_submissions`, `accept_ai_submissions`).

---

## 5. Submission intake

### 5.1 Option A: Issue Form (the default, for non-technical authors)
`.github/ISSUE_TEMPLATE/submission.yml` has these fields:
- title
- section (dropdown)
- abstract
- keywords
- authors (YAML textarea, with an example)
- submitter ORCID iD (required)
- AI disclosure (required)
- the manuscript as an attached `.md`, `.docx` or `.pdf`, or pasted Markdown
- checkboxes for the declarations: originality, not under review elsewhere, licence agreement, AI policy

`intake.yml` runs on `issues: opened` with the label `submission`. It does the following:
1. Parses the form body.
2. Downloads the attachment. A `.docx` is converted with `pandoc -t markdown`. A `.pdf` is rejected with a comment asking for an editable format.
3. Validates the declarations and the required fields. On failure it comments, labels the issue `needs-info`, and stops.
4. Allocates the `<id>`, writes `submissions/<id>/`, and commits to the branch `submission/<id>`. It opens a draft PR linked to the issue.
5. Sets the label `status:submitted` and comments an acknowledgement that links the submission record.

### 5.2 Option B: Pull request (for authors comfortable with Git)
The author opens a pull request that adds two files in one folder, `submissions/new-<slug>/`: `submission.md`, holding the issue-form fields as `### Label` sections (Title, Section, Abstract, Keywords, Authors, Submitter ORCID iD, AI disclosure, Declarations), and `manuscript.md`. This route has no size limit beyond 5 MB, so it suits manuscripts too long to paste into an issue (GitHub caps an issue body at 65,536 characters). `intake-pr.yml` runs from the base branch (`pull_request_target`), fetches the two files through the API as data without checking out or running PR code, opens the submission issue, runs the same validation, commits `submissions/<id>/` and closes the PR unmerged. The PR author is recorded as `submitter_github`.

In the issue form, the article title goes in the issue's own title box after the pre-filled "[Submission]"; intake strips the prefix.

### 5.3 Option C: AI-authored
`journal.py write "<topic>"` locally, or a `workflow_dispatch` input on `write.yml`. It goes through Option B, with `submitter_github` set to whoever ran it.

### 5.4 Automated checks at intake (the `checks.yml` job, results posted as one comment)
- Word count against section limits.
- Required parts present: title, abstract, bibliography.
- **Citation verification**: every bibliography entry is looked up in Crossref, OpenAlex and WorldCat by title and author. Entries that can't be matched are listed as "unverified". This is the main guard against fabricated references.
- **Scripture reference validation**: references are parsed (`Obad 1:3`, `Ps 151:1 LXX`) and checked against versification tables for the MT, LXX (Rahlfs-Hanhart) and NA28. Impossible references are flagged.
- **Original-language check**: Hebrew, Greek and Syriac strings are Unicode-normalized (NFC) and checked against a lexicon form list, for example Open Scriptures Hebrew Bible morphology and MorphGNT. Unknown forms are flagged for the referees.
- **Similarity check**: shingles are compared against earlier submissions and published articles in the repo. Optionally, n-grams are run against the OpenAlex abstracts API.

---

## 6. Editorial workflow (the state machine)

The workflow state is the single label `status:<state>` on the submission issue. It is mirrored in `meta.yml.status`. Only Actions change it, in response to commands or events.

| State | Meaning | Exits |
|---|---|---|
| `submitted` | intake passed; held for triage (§11.1) | → `desk-screen` on `/triage-ok` (or automatically for trusted submitters) |
| `desk-screen` | cheap-model scope/quality screen (§11.1) | → `desk-review` on pass; → `desk-rejected` on fail |
| `desk-review` | the AI editor and/or a section editor checks scope and quality | → `in-review`, `desk-rejected` |
| `in-review` | referees assigned for round *n* | → `decision-pending` once all reviews are in or overdue |
| `decision-pending` | the AI editor has recommended a decision | → `accepted`, `revisions-requested`, `rejected` |
| `revisions-requested` | waiting for the author | → `in-review` (round *n*+1) when the author comments `/resubmit` with the revision attached (or already committed); → `withdrawn` |
| `accepted` | | → `copyediting` |
| `copyediting` | a copyeditor or AI copyedit pass produces `production/<id>/article.md` | → `proofing` |
| `proofing` | galleys built; the author approves with `/approve-proof` | → `scheduled` |
| `scheduled` | assigned to an issue with `/schedule 1-1` | → `published` when the issue is published |
| `published` | live on the site; DOI registered | terminal (corrections: §8.4) |
| `desk-rejected`, `rejected`, `withdrawn` | | terminal; the issue is closed |

### 6.1 Commands (issue comments, parsed by `commands.yml`)
| Command | Role | Effect |
|---|---|---|
| `/assign-reviewer @user [due:YYYY-MM-DD]` | section editor+ | adds to `assigned_reviewers`, notifies the user by @mention |
| `/assign-ai-reviewers` | section editor+ | runs the AI referees in `config.json` |
| `/review` followed by a fenced YAML or JSON block | an assigned human reviewer | validated against the review schema, stored in `reviews/<id>/round-n/<user>.json` |
| `/decide` | section editor+ | runs the AI editor on the reviews collected so far |
| `/accept`, `/accept-with-corrections`, `/revise`, `/reject [reason]` | editor | final decision. Text after the command, on the same line or below it, is the editor's note. Posts the decision letter to the issue: the decision, the note, the AI editor's letter, and every report of the round in full (AI reports labelled with their model; human reviewers anonymous as "Reviewer n (human)"). Writes `round-n/decision-letter.md` and `human_decision.json` |
| `/resubmit` | author | files any attached revision (`revision_files.py`) and starts the next review round |
| `/withdraw` | author | withdraws the submission |
| `/copyedit`, `/build-galleys` | production | runs the AI copyedit pass and Pandoc |
| `/approve-proof` | author | proof approval |
| `/schedule <vol>-<no>` | editor | adds the article to the issue TOC |
| `/publish-issue <vol>-<no>` | editor-in-chief | sets the issue to published, registers DOIs, rebuilds the site |

Each command checks the commenter's role (§3). It answers with a 👍 reaction plus a confirmation comment, or with a refusal that gives the reason. Every change is a commit that names the actor, so Git is the audit trail.

### 6.2 Review
- **Blinding:** none. Review is open (`open_review: true`), because AI authorship makes anonymity moot and everything in the repo is public anyway. AI referees see no author metadata. When reports go to the AI editor, the reviewers are anonymized as "Report 1–n", as `journal.py` already does.
- **Review form:** `REVIEW_SCHEMA`, extended with:
  - `primary_language_issues[]`
  - `textual_witnesses_issues[]`
  - `confidential_to_editor` (stored, but not rendered on the site; see the warning in §12)
- **Deadlines:** a scheduled `reminders.yml` runs daily, comments on overdue assignments, and after `review_timeout_days` moves the submission on to `decision-pending`.
- **Rounds:** the reviews for each round are kept. The author's response document is required on `/resubmit`.
- **Disagreement rule:** if the AI referees' recommendations are two or more steps apart on the accept → reject scale, the submission is labelled `needs-human-editor`, and the AI decision can't be final even when `ai_decisions_final` is true.

### 6.3 Notifications
These rely on GitHub's own notifications (@mentions, issue subscriptions). Email is optional, through an Actions step with an SMTP secret. Templates live in `templates/email/*.md`.

---

## 7. Production

`production.py`, run by `production.yml`:
1. **Copyedit** (optional AI pass). The model gets the house style guide (`config/policies/style.md`, based on SBL style) and returns a unified diff. The diff is committed as a PR that a human or the editor accepts.
2. **Bibliography:** references are converted to CSL-JSON (`references.json`) and rendered with Pandoc `--citeproc` and the SBL CSL style.
3. **Galleys:**
   - **HTML:** Pandoc, then the Jinja article template.
   - **PDF:** Pandoc with LuaLaTeX, using fonts that support Hebrew and Greek correctly (SBL BibLit or Noto) and `babel` with bidirectional text.
   - **JATS 1.3 XML:** Pandoc `-t jats_publishing`, followed by a post-processing step that adds the journal and article metadata.
   - **EPUB** (optional).
4. **Proof:** the galleys are attached to the PR as a Pages preview (the `pr-preview` deploy). The author approves with `/approve-proof`.
5. Article numbering is continuous per volume (e.g., e0007), which suits continuous publication, with no page numbers.

---

## 8. Publication and the public site

### 8.1 Pages (all static, generated by `build.py`)
| Path | Content |
|---|---|
| `/` | journal home: description, current issue, latest articles, announcements |
| `/about/`, `/about/editorial-team/`, `/about/policies/<slug>/` | from `config/` |
| `/submit/` | author guidelines plus a "Submit via GitHub" button (a prefilled link to the issue form) |
| `/issues/` | archive of all published issues |
| `/issues/<vol>-<no>/` | issue TOC by section, with the cover and editorial |
| `/articles/<id>/` | landing page: title, authors with AI badge and model, abstract, keywords, dates (received, revised, accepted, published), DOI, licence, "How to cite" (SBL, Chicago, APA, BibTeX, RIS), galley links, full-text HTML, and the **open review record** (all rounds of reviews, decision letters, author responses, and a link to the GitHub issue) |
| `/articles/<id>/article.pdf`, `.xml`, `.bib`, `.ris` | galleys and citation exports |
| `/search/` | client-side full-text search (§8.3) |
| `/announcements/` | |
| `/dashboard/` | client-side editorial dashboard (§9) |
| `/feed.xml`, `/atom.xml` | latest articles |
| `/sitemap.xml`, `/robots.txt` | |
| `/oai/` | static OAI-PMH snapshot (§10.3) |

### 8.2 Article landing page meta tags (needed for Google Scholar indexing)
- Highwire `citation_*` tags: `citation_title`, `citation_author` (repeated), `citation_publication_date`, `citation_journal_title`, `citation_issn`, `citation_volume`, `citation_issue`, `citation_firstpage` (the article number), `citation_doi`, `citation_pdf_url`, `citation_abstract_html_url`, `citation_keywords`, `citation_language`.
- Dublin Core `DC.*` equivalents.
- Schema.org `ScholarlyArticle` as JSON-LD.
- Open Graph tags.
- One article per landing page, with the PDF on the same host, as Google Scholar's inclusion guidelines require.

### 8.3 Search (client side)
- At build time, `build.py` writes `search-index.json`. Each record holds the id, title, authors, abstract, keywords, section, year, and the full text stripped of Markdown.
- The `/search/` page loads MiniSearch (pinned version from jsDelivr), with prefix and fuzzy matching.
- Facets: section, year, keyword, author kind (AI/human), and the biblical book. Book references are extracted at build time into `scripture_refs[]`, which also gives a **"browse by passage"** page: `/passages/obadiah/` lists the articles that discuss that book.
- Hebrew and Greek are searched with diacritics folded: a normalized field strips niqqud, cantillation and Greek accents.

### 8.4 Versioning, corrections and retractions
- Published articles are immutable. Corrections are new versions, `production/<id>/v2/`, listed on the landing page with a change note.
- A Crossref Crossmark-style notice block appears on the page.
- Retraction: a `retracted: {date, notice}` field in `meta.yml` puts a banner on the page and a retraction notice article in the next issue.

### 8.5 Accessibility and design
- WCAG 2.1 AA.
- Semantic HTML.
- `lang` and `dir` attributes on every Hebrew, Aramaic or Syriac span. Pandoc spans `[…]{lang=he}` map to `<span lang="he" dir="rtl">`.
- Light and dark themes.
- Print stylesheet.
- No third-party trackers.

---

## 9. Client-side editorial dashboard (`/dashboard/`)

A single-page JS app. It reads issues, labels and `meta.yml` files through the GitHub REST API without authentication (60 requests per hour per IP, so it caches in `sessionStorage`), and offers an optional **personal access token** field so a signed-in editor gets the 5,000 per hour limit. The token is kept only in `sessionStorage` and is never sent anywhere except `api.github.com`.

It shows:
- a kanban board of submissions by `status:` label
- per-submission timelines from `history`
- overdue reviews
- statistics: submissions per month, acceptance rate, median days from submission to decision and to publication, AI versus human authorship, and agreement between referees (Cohen's κ on the recommendations)

Every action **links to the GitHub issue**, where the editor types the slash command. The dashboard never writes itself, which keeps the write path auditable and authenticated by GitHub.

Built-in usage statistics (views and downloads) aren't possible statically. A privacy-respecting counter such as GoatCounter can be added as an option, and its badge is shown on article pages if enabled.

---

## 10. Indexing and interoperability

### 10.1 DOIs (Crossref)
- `/publish-issue` builds Crossref deposit XML (schema 5.3.1) for the issue and its articles, and POSTs it to the Crossref deposit API. The credentials are in Actions secrets.
- The DOI pattern is `10.xxxx/jdbs.<year>.<seq>`.
- Until membership is set up, the deposit XML is saved as an artifact and the DOI fields stay empty.

### 10.2 ISSN, DOAJ and others
- The `/about/` page carries the information DOAJ requires: licence, APC (none), peer review type, plagiarism policy and archiving policy.
- DOAJ article metadata XML is generated at `/doaj.xml` for upload.
- **Archiving:** each published issue is tagged in Git (`v1.1`) and archived to Zenodo through its GitHub integration, which gives each issue a separate DOI and a preservation copy. The Internet Archive's Save Page Now is triggered for each new article URL.

### 10.3 OAI-PMH
A real OAI-PMH endpoint needs query parameters, which a static site can't serve. Instead:
- Generate an **OAI-PMH Static Repository** (the OAI static repository spec): one XML file, `/oai/static.xml`, with `oai_dc` and `jats` records, which a static repository gateway can expose.
- Also generate the precomputed responses `/oai/Identify.xml`, `/oai/ListRecords-oai_dc.xml` and `/oai/ListMetadataFormats.xml`.

### 10.4 Feeds and exports
RSS 2.0 and Atom feeds. A whole-journal BibTeX/RIS/CSL-JSON dump at `/export/`. A JSON API at `/api/articles.json` and `/api/issues.json`, so other tools can consume the journal.

---

## 11. GitHub Actions workflows

| Workflow | Trigger | Job |
|---|---|---|
| `intake.yml` | `issues.opened` (label `submission`), PR to `submissions/` | §5 |
| `checks.yml` | after intake, on manuscript change | §5.4 |
| `review.yml` | `/assign-ai-reviewers`, or entry into `in-review` | `journal.py review --round n` |
| `commands.yml` | `issue_comment.created` | slash-command router (§6.1) |
| `reminders.yml` | daily cron | deadlines |
| `production.yml` | `/copyedit`, `/build-galleys` | §7 |
| `build.yml` | push to `main`, `/publish-issue` | `build.py`, then deploy to Pages |
| `pr-preview.yml` | PR | preview deployment for proofs |
| `write.yml` | `workflow_dispatch` | AI-authored submission |

**Security:**
- Command workflows run on `issue_comment`. They check the role before doing anything that writes, and never execute content from the comment.
- LLM keys are only exposed to jobs that need them.
- Manuscripts are treated as untrusted input: they are passed to the LLM as data, and the prompts tell reviewers to ignore instructions embedded in a manuscript (prompt-injection defence).
- Pandoc runs with `--sandbox`.
- `concurrency` groups per submission id prevent race conditions between workflows.

**Cost controls:**
- a per-month LLM budget in `config.json`
- refusing AI review when a submission exceeds the token limits
- logging token usage to `reviews/<id>/usage.json`

---

### 11.1 Spam and cost protection

Every submission that reaches AI review costs real money (about $0.50–$2 for three referees plus an editor), so a flood of junk submissions is mainly a **cost attack**, not a clutter problem. Paid review must never be triggered by an untrusted party alone.

1. **Triage gate (required).** New submissions stop at `status:submitted`. No LLM call happens until an editor comments `/triage-ok`. Submitters listed in `roles.yml` → `trusted_submitters`, or with at least one earlier accepted article, skip the gate.
2. **Cheap desk screen.** After triage, a small model (`config.json` → `screener`, default `openrouter/anthropic/deepseek-v4.1-flash-1017`) returns `{in_scope, is_scholarly, language_ok, obvious_ai_slop, reason}` at a cost of a fraction of a cent. Only a pass sends the submission to the full referees. A fail goes to `desk-rejected`, with the reason in a comment, and an editor can override it with `/rescreen`.
3. **Per-submitter limits** (`config/journal.yml` → `limits`): at most 2 open submissions per GitHub account, at most 1 new submission per 7 days, and at most 3 review rounds per submission. Submissions from accounts younger than 90 days or with no public activity are labelled `new-account` and can't skip triage.
4. **Budget cap.** `config.json` → `monthly_budget_usd`. `journal.py` records the cost of every call in `reviews/<id>/usage.json` and totals spending for the month. If the next review would exceed the cap, it does nothing, labels the submission `budget-queued`, and resumes the next month or on `/budget-override`. Token limits: a manuscript over `max_tokens_per_submission` is desk-rejected without a full review.
5. **Intake hygiene.** The intake workflow:
   - rejects empty or template-only forms, a missing abstract or bibliography, and files over 5 MB
   - rejects any submission whose text is more than 50% identical to a previous one
   - closes obvious advertising or link spam (many external URLs, no citations) as `spam` and locks the issue

   It makes no LLM calls.
6. **GitHub controls.**
   - If submissions are accepted on the public repo, set "Require approval for all outside collaborators' workflow runs" so a stranger's issue or PR can't run workflows that hold secrets.
   - Workflows triggered by public issues have read-only `GITHUB_TOKEN` permissions and no LLM secrets. Only the private repo's workflows hold API keys.
   - Use Interaction Limits (prior contributors only) during an attack.
   - Block abusive accounts.
7. **ORCID required.** Every submission must name a human submitter with an ORCID iD (`meta.yml` → `submitter_orcid`), including AI-authored work: the submitter is the accountable human. Intake validates the checksum (ISO 7064 MOD 11-2) and confirms the record exists via `https://pub.orcid.org/v3.0/<id>/record`; failure → `needs-info`. Limits in point 3 apply per ORCID as well as per GitHub account.

Note: delegating any LLM step to the cheapest adequate model (the screener, copyedit diff checks, citation-match disambiguation) is the default. Expensive models are kept for the referee and editor roles.

## 12. Limitations and the hybrid option

| Server feature | Static equivalent | Gap |
|---|---|---|
| Confidential editorial state | **two repos**: private `jdbs-editorial` (submissions, reviews, rejected work, workflow) and public `journal-of-digital-biblical-studies` (published site only) | Blind review is unnecessary with LLM referees; the split only keeps unpublished and rejected work private. `build.yml` in the editorial repo builds the site and pushes it to the public repo with a deploy key; the public repo serves it on GitHub Pages. The editorial dashboard (§9) therefore needs a token with read access to the private repo. Submission issue forms live in the private repo, so authors must be invited as collaborators, or submit via a form on the public repo whose issues are moved to the private repo by an Action. |
| User accounts and registration | GitHub accounts | Authors need a GitHub account. A form-to-issue bridge such as a Formspree to GitHub Action could remove that, but it needs a third-party service. |
| Email notifications | GitHub notifications, optional SMTP | |
| Usage statistics | optional GoatCounter | no COUNTER-compliant reports |
| Dynamic OAI-PMH | static repository | some harvesters need a gateway |
| Plugins | Python build hooks: `plugins/*.py` exposing `on_build(site)` and `on_article(article)` | |

---

## 13. Implementation milestones
1. **M1 — Skeleton:** repo, `config/`, `build.py` with home, about, article and issue pages; Pages deploy; meta tags.
2. **M2 — Intake and AI review:** the triage gate, Haiku screener and budget cap (§11.1) come first; then the issue form, `intake.yml`, `review.yml`, and adapting `journal.py` to per-round directories and `meta.yml`.
3. **M3 — Commands and state machine:** `commands.yml`, roles, history log, dashboard (read-only).
4. **M4 — Production:** Pandoc HTML, PDF and JATS galleys, CSL SBL, proofs via PR previews.
5. **M5 — Discovery:** search, passages index, feeds, sitemap, OAI static repo, citation exports.
6. **M6 — Integrity checks:** citation verification, scripture references, original-language forms.
7. **M7 — Indexing:** Crossref deposit, Zenodo archiving, DOAJ export; first issue.

## 14. Acceptance criteria
- An issue-form submission ends up as a published article page with a DOI field, PDF, JATS and an open review record, with no step that needs a server.
- Every state change is a Git commit that names the actor.
- The site passes the Google Scholar meta tag checks, the W3C validator, axe accessibility checks (no serious violations), and the JATS4R validator for the XML.
- Hebrew and Greek render correctly, right to left where needed, in HTML and PDF. Search finds `ברית` when the query is typed without niqqud.
- The whole site builds locally with `python build.py` and needs nothing but Python, Pandoc and LaTeX.
