#!/usr/bin/env bash
# Push, rebasing onto concurrent bot commits (several workflows write to main). Retries with backoff.
for i in 1 2 3 4 5; do
  git push -q && exit 0
  sleep $((i * 3)); git pull -q --rebase || exit 1
done
exit 1
