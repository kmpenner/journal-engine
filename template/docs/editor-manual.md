# Editor's Manual: Journal of Digital Biblical Studies

This manual explains how editors run the journal. Each submission is a GitHub issue in the private repository `kmpenner/jdbs-editorial`. Editors act by posting slash commands as comments on that issue, and GitHub Actions carry them out. The details are in `SPEC.md`. This manual covers what editors do, and the order they do it in.

## 1. Roles

Roles are assigned by GitHub username in `config/roles.yml`.

| Role | `roles.yml` key | What the role can do |
|---|---|---|
| Editor (editor-in-chief or managing editor) | `editors` | Everything a section editor can do. Make final decisions (`/accept`, `/accept-with-corrections`, `/revise`, `/reject`), `/rescreen`, `/budget-override`, `/schedule`, `/publish-issue` |
| Section editor | `section_editors` (each entry: `user` and `sections`) | `/triage-ok`, assign reviewers, run the AI editor (`/decide`) |
| Human reviewer | `reviewers` | Post `/review` on submissions they are assigned to |
| Production | `production` | `/copyedit` and `/build-galleys` |
| Trusted submitter | `trusted_submitters` | Their submissions skip the triage gate |

Add each person's display name under `names:`. The editorial-team page shows it, and decision letters are signed with it. If a name is missing, the letter is signed with the GitHub username.

Every command checks the commenter's role and the submission's current state. If the command is accepted, the comment gets a 👍 reaction and a confirmation reply. If it is refused, the reply gives the reason. Every change is a commit that names who acted, so the repository's history is the audit trail.

## 2. Where to look

- **The issue.** Its `status:` label shows the current state. Its comments are the record of what happened.
- **`submissions/<id>/`.** Holds `meta.yml` (the record, with its `history`) and `manuscript.md`.
- **`reviews/<id>/`.**
  - `screen.json`, the desk screen result.
  - `round-<n>/`, one folder per review round, containing:
    - one JSON file per referee;
    - `decision.json` and `letter.md`, the AI editor's decision and draft letter;
    - `human_decision.json` and `decision-letter.md`, written once you decide.
- **The dashboard** (`/dashboard/` on the public site). A board of submissions by state, with overdue reviews and statistics. It only links to issues; all actions happen on the issue itself.
- **The Actions tab.** Shows the run for each step. If a command gets no reply within about two minutes, check here.

## 3. The workflow, step by step

```
submitted → desk-screen → desk-review → in-review → decision-pending
   → revisions-requested → (resubmit) → in-review → …
   → accepted → copyediting → proofing → scheduled → published
Terminal states: desk-rejected, rejected, withdrawn
```

### 3.1 Intake (automatic)

Authors submit through the issue form, or by pull request for large manuscripts (SPEC §5.2). Intake checks:
- the required fields and the ORCID iD;
- the word limit for the section (Works Cited and appendices are not counted);
- per-account limits;
- duplicates;
- spam.

The result is one of three states:
- **`submitted`**: the checks passed. Triage the submission (§3.2).
- **`needs-info`**: intake has commented with the problems. The author edits the issue, and intake runs again. You need not do anything.
- **`spam`**: the issue is closed and locked.

Warnings do not block a submission, but read them. Example: "resubmission of 2026-0002 (rejected), similarity 0.65".

### 3.2 Triage: the cost gate

No paid model runs until a section editor or editor approves the submission. Spend a minute on it:
- Is it a real scholarly submission in scope?
- Is it in a language we publish?
- Is the AI disclosure plausible?
- Is the account new? A `new-account` label means it is.

Then do one of the following:
- `/triage-ok` sends it to the desk screen.
- `/reject <reason>` is not allowed in `submitted`. To turn away an obvious misfit, close the issue with a comment, or leave the submission until the author withdraws it.

Submitters listed in `trusted_submitters`, or who already have an accepted article, skip this step.

### 3.3 Desk screen and AI review (automatic)

After `/triage-ok`, a cheap model screens the submission for scope and quality. The result is posted as "AI screen finished".
- **Pass**: the state becomes `desk-review`, and the AI referees in `config.json` start at once. When they finish, the AI editor weighs their reports, and the state becomes `decision-pending`.
- **Fail**: the state becomes `desk-rejected`, with the reason posted. If you disagree, comment `/rescreen` (editor only) to run the screen again.

If the next review would go over `monthly_budget_usd`, the submission is labelled `budget-queued` and waits until next month. An editor can comment `/budget-override` to let it through.

### 3.4 Human reviewers (optional)

To add a human referee, comment while the submission is in `desk-review` or `in-review`:

```
/assign-reviewer @username due:2026-12-15
```

The reviewer must be listed under `reviewers` in `roles.yml`. They post their review as a `/review` comment followed by a fenced YAML block. The block has the same fields as the AI reports:
- `summary`, `strengths`, `weaknesses`, `suspect_citations`;
- the four scores 1–10 (`originality`, `soundness`, `clarity`, `significance`);
- `recommendation`: `accept`, `minor_revisions`, `major_revisions` or `reject`.

`reminders.yml` comments on overdue reviews every day. After `review_timeout_days` it moves the submission on without them.

Timing matters. The AI round starts as soon as the screen passes, so a human review usually arrives after the AI editor has already recommended a decision. To have the AI editor weigh the human report as well, comment `/decide` while the submission is still `in-review`. Otherwise, read the human report yourself before deciding.

### 3.5 Deciding

The submission is now in `decision-pending`. The AI editor's comment shows its recommendation and the mean score. The issue is labelled `ai-recommends:<decision>`. If the referees disagree by two or more steps, it is also labelled `needs-human-editor`.

Before deciding:
1. Read the AI editor's letter (`reviews/<id>/round-<n>/letter.md`) and each referee report.
2. Check the claims the referees disagree on. Pay most attention to primary-language data and citations, where AI referees are most likely to be wrong.
3. Check any `suspect_citations` yourself. A referee's doubt about a reference is a prompt to look it up, not a finding.

Then comment with your decision. Anything after the command is your note to the author, whether on the same line or on the lines below:

```
/revise
Please start with the database corrections in point 1. The reviewers' doubts
about Reichenbach can be answered by citing the edition you used.
```

| Command | Allowed in | Result |
|---|---|---|
| `/accept` | `decision-pending`, `revisions-requested` | `accepted` |
| `/accept-with-corrections` | `decision-pending` | `revisions-requested`; the resubmission goes to the AI editor alone (`/decide`), with no referee round, and may follow the final round |
| `/revise` | `decision-pending` | `revisions-requested` |
| `/reject` | `decision-pending`, `desk-review`, `in-review` | `rejected` (terminal) |

You are not bound by the AI recommendation, because `ai_decisions_final` is `false` in `config/journal.yml`.

**The decision letter.** Your command posts the decision letter on the issue, and GitHub notifies the author. The letter is written automatically. It:
- is addressed to the corresponding author by name;
- states the decision and the title;
- gives your note;
- gives the AI editor's assessment, labelled AI-generated with its model;
- adds, for `/accept-with-corrections`, the list of corrections from `decision.json`;
- adds, for `/revise` and `/accept-with-corrections`, the instruction to resubmit;
- is signed with your name from `roles.yml` and your role;
- ends with every report from the round in full. AI reports name their model. Human reviewers appear only as "Reviewer n (human)".

A copy is saved as `decision-letter.md`. The AI editor's letter appears in the decision letter, so if it says something you disagree with, correct it in your note.

### 3.6 Revisions

**Convergence rules.** These are in `prompts/` and are also enforced in `journal.py` (`enforce_convergence`):
- The AI editor keeps a ledger of points in `decision.json` (`points`: id, text, conclusion_changing, fixable, status). From round 2 on, referees get the ledger and their own earlier report. They mark each point and flag any new one.
- A `revise` needs an open point that is conclusion-changing and fixable. Otherwise it becomes `accept_with_corrections`. `convergence_notes` and `model_decision` record what the model chose.
- The final round (`max_review_rounds`, now 3) does not offer `revise`.
- From round 2 on, if every open blocking point is new in that round, the submission is labelled `needs-human-editor`. Check those points yourself before deciding.

The author revises the manuscript and posts a `/resubmit` comment with the files attached (see `docs/author-guide.md` §3). The workflow downloads the attachments with `revision_files.py` and files them under `submissions/<id>/`:
- the `.md` whose name contains "response" becomes `response-v<n>.md`;
- the one other `.md` becomes `manuscript.md`;
- anything else allowed (`.docx`, data, code) goes to `supplementary/round-<n>/`.

The files are committed only if the command is accepted, and round *n*+1 then starts with a new AI review. The limit is `max_review_rounds`, which is 4. If the author sends the files some other way, commit them yourself and have the author post `/resubmit` without attachments; the command then uses the files already in the repository.

A mistyped command close to a real one (for example `/resbmit`) gets a reply suggesting the right one.

An author can `/withdraw` at any point before acceptance.

### 3.7 Production

Production commands are open to the `production` role and to editors.

1. `/copyedit` runs the AI copyedit pass against `config/policies/style.md` (SBL style). The result is a diff for a human to accept.
2. `/build-galleys` builds the HTML, PDF and JATS XML galleys. The state becomes `proofing`.
3. The author checks the proof and comments `/approve-proof`.
4. An editor comments `/schedule <vol>-<no>`, for example `/schedule 1-1`, to put the article in an issue's table of contents. This needs the proof to have been approved.
5. An editor comments `/publish-issue <vol>-<no>`. This publishes the whole issue, registers the DOIs (Crossref and Zenodo), and rebuilds the public site.

Published articles are never edited. A correction is a new version with a change note. A retraction is a `retracted:` field in `meta.yml`, which puts a banner on the article page (SPEC §8.4).

## 4. Command reference

| Command | Who | State(s) |
|---|---|---|
| `/triage-ok` | section editor+ | `submitted` |
| `/rescreen` | editor | `desk-rejected` |
| `/assign-reviewer @user [due:YYYY-MM-DD]` | section editor+ | `desk-review`, `in-review` |
| `/assign-ai-reviewers` | section editor+ | `desk-review`, `in-review` |
| `/review` + YAML block | assigned reviewer | `in-review` |
| `/decide` | section editor+ | `in-review` |
| `/accept`, `/revise`, `/reject` [note] | editor | see §3.5 |
| `/budget-override` | editor | any active state |
| `/resubmit`, `/withdraw`, `/approve-proof` | author | see §3.6–3.7 |
| `/copyedit`, `/build-galleys` | production | `accepted`/`copyediting`, `copyediting`/`proofing` |
| `/schedule <vol>-<no>` | editor | `proofing` |
| `/publish-issue <vol>-<no>` | editor | `scheduled` |

## 5. Policies to keep in mind

- **Open review.** Reports are published with the article. Write your note to the author knowing it will be public.
- **AI disclosure.** Authors must disclose AI use, and it appears on the article page. A missing or implausible disclosure is a reason to ask the author before triage.
- **Accountable human.** Every submission names a human submitter with an ORCID iD, including AI-authored work.
- **Cost.** A full review costs roughly $0.50–$2. The triage gate is the main protection against a flood of junk submissions, so do not `/triage-ok` in bulk.
- **Conflicts of interest.** Do not decide on your own submission or a close colleague's. Ask another editor to issue the decision, or record the conflict in your note.

## 6. Troubleshooting

| Symptom | What to do |
|---|---|
| A command got no 👍 and no reply | Check the Actions tab for the `commands` run. Your comment must begin with the command. |
| "Refused: … is not allowed in state …" | Check the `status:` label. Each command works only in certain states (§4). |
| "Refused: @you lacks the … role" | Add yourself to `config/roles.yml` and push the change. |
| Two `status:` labels | Remove the stale one. Intake and commands now clear old labels. |
| `budget-queued` | Wait for next month, or comment `/budget-override`. |
| `/resubmit` refused: "could not download … (HTTP Error 404 …)" | The workflow's built-in token cannot read attachments in a private repository. Set the `ATTACHMENTS_TOKEN` repository secret to a personal access token of an editor who can read `jdbs-editorial` (a classic token with `repo` scope). The author then posts a new `/resubmit` comment. |
| A review run fails with `llm failed … 402 - Insufficient credits` | The OpenRouter account is out of credit. Add credit at openrouter.ai (Settings → Credits), then re-run `review.yml` with `step: review`, the submission id and the issue number. |
| The AI review never started after the screen passed | Re-run `review.yml` from the Actions tab, with `step: review` and the submission id. |
