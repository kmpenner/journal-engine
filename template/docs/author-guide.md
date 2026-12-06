# Author's Guide: Journal of Digital Biblical Studies

This guide explains how to submit an article, follow its review, revise it, and approve the proof. Each submission is a GitHub issue. You act on it by posting a comment that begins with a command, for example `/resubmit`. A command must be the first thing in the comment and spelled exactly; anything else is read as an ordinary comment.

## 1. Submitting

- **Short manuscripts:** open a new issue with the submission form and paste the manuscript into it.
- **Long manuscripts:** open a pull request that adds two files in a folder `submissions/new-<short-name>/`:
  - `submission.md`, with the form's fields as headings (`### Title`, `### Abstract`, `### Section`, …);
  - `manuscript.md`, the article in Markdown.

  The bot opens the submission issue for you and closes the pull request.

You need an ORCID iD, a statement of any AI use, and a manuscript within the word limit for your section. Works Cited and appendices don't count towards the limit. If anything is missing, the bot comments with the problem and the issue is marked `needs-info`; edit the issue to fix it.

## 2. During review

The issue's `status:` label shows where your submission is. You will be notified on the issue when the editor decides. The decision letter includes every reviewer's report in full. Reports are published with the article if it is accepted, so expect your response to be public as well.

## 3. Revising

When the decision is **Revise and resubmit** or **Accept with corrections**:

1. Revise the manuscript.
2. Write a response to the reviewers that answers each point in the decision letter in order and says what you changed.
3. Post **one** comment on your issue. Its first line must be exactly:

   ```
   /resubmit
   ```

   Attach these files to the same comment (drag them into the comment box):
   - **The revised manuscript**, as one Markdown file (`.md`). Any name will do; it replaces `manuscript.md`.
   - **Your response**, as a Markdown file whose name contains `response`, for example `response-v2.md`.
   - **Optional extras**: a `.docx` copy, revised data or code (`.tsv`, `.csv`, `.zip`, `.py`, …). These are kept with the round as supplementary files.

   The bot files the attachments, starts the next review round, and replies to confirm. If something is wrong, such as two manuscript files, a missing response or a file type it does not accept, it replies "Refused" with the reason and nothing changes. Fix the problem and post a new comment; editing the old one does nothing.

   If you mistype the command, the bot suggests the right one. Post a new comment with the correct spelling.

There are at most three rounds of review. In the last round the decision is accept, accept with corrections, or reject.

**Accept with corrections** means the article is accepted once you make the corrections listed in the letter. Resubmit in the same way. The editor checks the corrections; the referees do not see the paper again, and their earlier points are not reopened.

How the review converges: the editor keeps a ledger of the points raised, each marked open, fixed, answered or dropped. A point you answer with a reasoned argument counts as settled. A further round is requested only for an open point that would change your conclusion and that a revision can fix. Slips found on a later reading become corrections.

## 4. Other commands

| Command | When |
|---|---|
| `/resubmit` + attached files | After a revise or accept-with-corrections decision |
| `/withdraw` | At any time before acceptance |
| `/approve-proof` | When the proof of your accepted article is ready |

## 5. After acceptance

The article is copyedited to SBL style, and you are sent a proof (HTML and PDF). Check it, then comment `/approve-proof`. The editor then schedules the article in an issue. Once published, an article is not edited. A correction appears as a new version with a note.
