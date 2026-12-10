#!/usr/bin/env bash
# One pass of ui's settings browser tests alone, for the B51 diagnostic (never merged).
# Usage, from packages/ui: bash ../../.github/b51-diag/settings-pass.sh N
# Writes <diag>/settings-N.txt (the pass's whole output, -rA summary included),
# <diag>/settings-N.xml (its JUnit report) and a failed test's traces under
# ui-traces/settings-N. <diag> is $B51_DIAG, else the checkout's diag folder; the workers
# are $B51_WORKERS, else auto as in the suite. Exits with pytest's code.
set -u
n=$1
diag=${B51_DIAG:-../../diag}
mkdir -p "$diag"
echo "settings pass $n starts $(date -u +%Y-%m-%dT%H:%M:%SZ)" | tee "$diag/settings-$n.txt"
uv run --locked --all-packages --all-extras pytest tests/test_browser_settings.py -m browser \
    --ui-browser chromium -n "${B51_WORKERS:-auto}" --ui-traces "ui-traces/settings-$n" -rA -v \
    --junitxml="$diag/settings-$n.xml" 2>&1 | tee -a "$diag/settings-$n.txt"
code=${PIPESTATUS[0]}
echo "settings pass $n ends $(date -u +%Y-%m-%dT%H:%M:%SZ), pytest exit $code" | tee -a "$diag/settings-$n.txt"
exit "$code"
