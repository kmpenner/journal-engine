# Notes for agents working on jdbs-editorial

- **Pull before pushing.** The workflows commit to `main` (intake, commands, reviews), so a local push is often rejected. Run `git pull --rebase` and then push. Verified 2026-11.
- **The SPEC is a plan, not a description.** Check the code before telling Ken what a command does. The SPEC said `/revise` sent the author a letter, but no code did that until 2026-11.
- **Tests:** `python` isn't on PATH, and the system Python has no pytest. Make a venv, install `requirements.txt` plus `pytest`, then run `python -m pytest -q`.
- **Issues opened with `github.token` don't trigger other workflows.** A workflow that opens an issue has to run the follow-on steps itself, as `intake-pr.yml` does.
- **After an issue event, check the run with `gh run list`.** Also check the issue's labels. A re-run once left two `status:` labels on the issue.
- **`~/projects/Research/journal` is not a git checkout.** Deploy by copying changed files into a clone of `kmpenner/jdbs-editorial`, running the tests there, then pull, commit and push. Diff the two first: the clone can hold workflow commits the local copy lacks, and `usage.json` must be merged, not overwritten. Verified 2026-11.
- **Simulating an author revision:** a single model call for manuscript plus response truncates at the default output limit and returns invalid JSON. Make two plain-text calls (manuscript, then response) with `-o max_tokens 64000`, and check the appendices survived. Verified 2026-11.
