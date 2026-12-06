#!/usr/bin/env bash
# Answer a journal's agent tasks on this machine, then hand the step back to GitHub.
# Usage: agent_worker.sh REPO_DIR [REPO_DIR ...]   (run from a systemd user timer; see README)
# For each editorial repo: pull, find tasks/<sid>/pending.json (written by review.yml on exit 4), answer the
# pending tasks with the local agent CLIs (tasks.py run), commit and push the replies, and re-run the step
# on GitHub with transport=tasks, which ingests the replies and posts the result.
set -uo pipefail
ENGINE="$(cd "$(dirname "$0")/.." && pwd)"
LOCK="${XDG_RUNTIME_DIR:-/tmp}/journal-agent-worker.lock"
exec 9>"$LOCK"; flock -n 9 || { echo "another worker is running"; exit 0; }
for repo in "$@"; do
  cd "$repo" || continue
  git pull -q --rebase || { echo "$repo: pull failed"; continue; }
  for marker in tasks/*/pending.json; do
    [ -f "$marker" ] || continue
    sid=$(basename "$(dirname "$marker")")
    step=$(python3 -c "import json;print(json.load(open('$marker'))['step'])")
    issue=$(python3 -c "import json;print(json.load(open('$marker')).get('issue',''))")
    echo "$repo: $sid $step"
    if ! JOURNAL_ROOT="$repo" PYTHONPATH="$ENGINE" python3 "$ENGINE/tasks.py" run --only "$sid"; then
      echo "$sid: some tasks failed; will retry next run"; continue
    fi
    git rm -q "$marker"
    git add "tasks/$sid"
    git commit -qm "Agent replies for $sid ($step)"
    git pull -q --rebase && git push -q || { echo "$sid: push failed"; continue; }
    gh workflow run review.yml -f id="$sid" -f step="$step" -f issue="$issue" -f transport=tasks
  done
done
