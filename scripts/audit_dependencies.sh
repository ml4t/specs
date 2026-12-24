#!/usr/bin/env bash
set -euo pipefail

out="${RUNNER_TEMP:?}/audit"
mkdir -p "$out"
scan() {
    local scope=$1 status=0
    shift
    uv export --quiet --no-emit-project "$@" -o "$out/$scope.txt"
    uv run --locked pip-audit --strict --require-hashes --disable-pip \
        -r "$out/$scope.txt" -f json -o "$out/$scope.json" || status=$?
    jq -e --argjson rc "$status" '
        (.dependencies | type == "array" and length > 0) and
        all(.dependencies[]; has("skip_reason") == false and (.vulns | type == "array")) and
        (if any(.dependencies[]; .vulns | length > 0) then 1 else 0 end) == $rc
    ' "$out/$scope.json" >/dev/null
    jq -c '.dependencies[] | select(.vulns | length > 0)' "$out/$scope.json"
}

# Collect both reports before enforcing findings. A scanner error remains fatal.
scan core --locked --no-dev
scan contributor --locked --all-groups
if jq -e 'any(.dependencies[]; .vulns | length > 0)' "$out/contributor.json" >/dev/null; then
    # Release and manual workflows have no trusted change baseline and stay strict.
    [[ "$GITHUB_EVENT_NAME" == pull_request || "$GITHUB_EVENT_NAME" == push ]]
    [[ "$BASE_SHA" =~ ^[0-9a-f]{40}$ ]]
    git merge-base --is-ancestor "$BASE_SHA" HEAD
    mkdir "$out/base"
    git show "$BASE_SHA:pyproject.toml" >"$out/base/pyproject.toml"
    git show "$BASE_SHA:uv.lock" >"$out/base/uv.lock"
    scan baseline --project "$out/base" --frozen --all-groups
    uv run --locked python .ecosystem/scripts/dependency_audit.py --scope specs/contributor \
        --candidate "$out/contributor.json" --baseline "$out/baseline.json"
fi
jq -e 'all(.dependencies[]; .vulns | length == 0)' "$out/core.json" >/dev/null
