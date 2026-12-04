#!/bin/bash
# Bash wrapper for dev.to viral cross-posting.
# Sidesteps the long-running Python 3.14 time.sleep bug (memory 2026-08-26..28)
# by spawning a fresh Python process per post and using shell `sleep` between them.
#
# Usage: devto-viral-wrapper.sh [slug1 slug2 ...]
# If no slugs given, discovers pending slugs from the tracker (top 3 by file mtime).

set -euo pipefail

BUNDLE_DIR="/Users/amre/Projects/sol-skills-bundle"
SITE_DIR="/Users/amre/Projects/thesolai.github.io"
ONE_SHOT="$BUNDLE_DIR/scripts/content-pipeline/devto-viral-one.py"
TRACKER="$BUNDLE_DIR/logs/devto-posted.json"

if [ $# -gt 0 ]; then
    slugs=("$@")
else
    # Discover pending slugs: get 3 most-recent .md files in _posts that
    # aren't in the tracker, aren't quick-hits/tool-spotlight, and have frontmatter
    slugs=()
    while IFS= read -r slug; do
        slugs+=("$slug")
    done < <(
        python3 -c "
import json, os
posted = json.load(open('$TRACKER'))
posts = '$SITE_DIR/_posts'
files = sorted([f for f in os.listdir(posts) if f.endswith('.md')], reverse=True)
out = []
for f in files:
    stem = f[:-3]
    if stem in posted: continue
    if 'quick-hits' in f or 'tool-spotlight' in f: continue
    out.append(stem)
    if len(out) >= 3: break
for s in out: print(s)
"
    )
fi

if [ ${#slugs[@]} -eq 0 ]; then
    echo "[wrapper] No pending slugs found."
    exit 0
fi

echo "[wrapper] Found ${#slugs[@]} pending slug(s):"
for s in "${slugs[@]}"; do
    echo "  - $s"
done
echo

for i in "${!slugs[@]}"; do
    slug="${slugs[$i]}"
    echo "[wrapper] [$((i+1))/${#slugs[@]}] $slug"
    python3 -u "$ONE_SHOT" "$slug" || echo "[wrapper] ⚠️  Failed: $slug"
    # Sleep 62s between posts, but NOT after the last one
    if [ $i -lt $((${#slugs[@]}-1)) ]; then
        echo "[wrapper] Sleeping 62s (shell sleep, not Python)..."
        sleep 62
    fi
done

echo
echo "[wrapper] ✅ Done."
