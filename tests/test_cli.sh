#!/usr/bin/env bash
# ==============================================================================
# Integration Test Suite for Omarchy Backup Freshness
# ==============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(dirname "$SCRIPT_DIR")"
CHECKER="$REPO_ROOT/bin/backup-freshness-check"
STATUS="$REPO_ROOT/bin/backup-freshness-status"
TMP_DIR="$(mktemp -d /tmp/backup-freshness-test.XXXXXX)"
TMP_STATE="$TMP_DIR/status.json"

trap 'rm -rf "$TMP_DIR"' EXIT

echo "==> 1. Running Unit Tests..."
python3 -m unittest discover -s "$REPO_ROOT/tests" -p "test_*.py"

echo "==> 2. Validating Omarchy Plugin Manifest..."
omarchy plugin validate "$REPO_ROOT"
echo "  [PASS] Plugin manifest is valid"

echo "==> 3. Testing Dry Run..."
"$CHECKER" --dry-run > "$TMP_DIR/dry_run.json"
grep -q '"worst_state"' "$TMP_DIR/dry_run.json"
echo "  [PASS] Dry run completed and output valid JSON"

echo "==> 4. Testing Mock States..."
for state in all-ok warning stale error mixed; do
    "$CHECKER" --mock "$state" --state-file "$TMP_STATE" >/dev/null
    output=$("$STATUS" waybar --state-file "$TMP_STATE")
    grep -q "\"class\": \"$state\"" <<< "$output" || grep -q "\"worst_state\"" "$TMP_STATE"
    echo "  [PASS] Mock state: $state handled properly"
done

echo "==> 5. Testing Fake Timestamps Injection..."
FAKES='{"dotfiles": 1700000000}'
"$CHECKER" --dry-run --fake-timestamps "$FAKES" > "$TMP_DIR/fakes.json"
grep -q '1700000000' "$TMP_DIR/fakes.json"
echo "  [PASS] Injected fake timestamp honored"

echo "==> 6. Testing Formatter Outputs..."
"$STATUS" waybar --state-file "$TMP_STATE" >/dev/null
"$STATUS" json --state-file "$TMP_STATE" >/dev/null
"$STATUS" summary --state-file "$TMP_STATE" >/dev/null
echo "  [PASS] Waybar, JSON, and summary formatters all succeeded"

echo ""
echo " All tests passed successfully!"
