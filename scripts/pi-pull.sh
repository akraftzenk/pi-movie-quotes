#!/usr/bin/env bash
# Update the frame from GitHub, for when it's away from home and deploy.ps1 can't reach it.
# Run on the Pi, e.g. from the Raspberry Pi Connect remote shell:
#
#     bash ~/pi-movie-quotes/scripts/pi-pull.sh
#
# Takes whatever is on GitHub's main branch, so commit and push first. Anything changed on the
# Pi itself in tracked files is discarded; data/, cache/ and .venv are gitignored and kept.
set -euo pipefail
cd "$(dirname "$0")/.."

git fetch --quiet origin main
git reset --quiet --hard origin/main
echo "Now at: $(git log -1 --format='%h %s (%cr)')"

exec bash scripts/pi-update.sh
