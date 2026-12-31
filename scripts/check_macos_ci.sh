#!/usr/bin/env bash
# Only push CI tests the branch commit directly. PR CI can test a merge commit.
set -euo pipefail

if [[ "$GITHUB_REF" != refs/heads/dev && "$GITHUB_REF" != refs/heads/main ]]; then
  echo "Select the dev or main branch." >&2
  exit 1
fi
if [[ "$REVIEWED_SHA" != "$GITHUB_SHA" || "$(git rev-parse HEAD)" != "$GITHUB_SHA" ]]; then
  echo "The reviewed commit must match the dispatch and checkout SHA." >&2
  exit 1
fi

branch=${GITHUB_REF#refs/heads/}
api="repos/$GITHUB_REPOSITORY"
# Inspect the latest run even if it is pending or failed, never an older success.
run=$(gh api "$api/actions/workflows/ci.yml/runs?event=push&branch=$branch&head_sha=$GITHUB_SHA&per_page=1" |
  jq -er --arg sha "$GITHUB_SHA" '.workflow_runs[0] |
    select(.head_sha == $sha and .status == "completed" and .conclusion == "success") | .id') || {
  echo "The latest CI push run for $GITHUB_SHA must have succeeded." >&2
  exit 1
}
gh api "$api/actions/runs/$run/jobs?filter=latest&per_page=100" |
  jq -e '["Python 3.11", "Python 3.13", "Frontend", "Chromium"] -
    [.jobs[] | select(.conclusion == "success") | .name] | length == 0' >/dev/null || {
  echo "CI run $run is missing a required successful job." >&2
  exit 1
}
if [[ "$(gh api "$api/branches/$branch" --jq .commit.sha)" != "$GITHUB_SHA" ]]; then
  echo "$branch moved since dispatch. Review its new commit first." >&2
  exit 1
fi
echo "Verified CI run $run for $branch at $GITHUB_SHA."
