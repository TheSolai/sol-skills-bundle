#!/usr/bin/env python3
"""One-shot dev.to viral cross-poster: publish ONE Jekyll post slug and exit.

Designed to be called from a bash wrapper. Each invocation is a fresh
Python process, which sidesteps the long-running Python 3.14 time.sleep
bug on this Mac (per memory 2026-08-26 / 2026-08-27 / 2026-08-28).

The devto-viral.py script's `time.sleep(62)` between cross-posts is the
unreliable part. This script does ONE post per invocation with no
in-process sleep, so each post is fast (~5-15s) and the parent bash
wrapper handles the inter-post sleep with shell `sleep 62` which is
unaffected by the Python scheduler issue.

Usage:
    python3 devto-viral-one.py <slug>

The script:
  1. Loads devto-viral.py as a module via importlib
  2. Reads the Jekyll post file for the given slug
  3. Calls devto-viral.build_devto_article() (which does the LLM
     adaptation via MiniMax — that HTTP call has a 90s timeout and is
     safe to run in a fresh process)
  4. Calls devto-viral.devto_post_article() (30s timeout, also safe)
  5. Updates the tracker in logs/devto-posted.json
  6. Exits
"""
import sys
import importlib.util
from pathlib import Path

slug = sys.argv[1] if len(sys.argv) > 1 else ""
if not slug:
    sys.exit("usage: devto-viral-one.py <slug>")

BUNDLE_DIR = Path("/Users/amre/Projects/sol-skills-bundle")
SITE_DIR = Path("/Users/amre/Projects/thesolai.github.io")
VIRAL_PATH = BUNDLE_DIR / "scripts/content-pipeline/devto-viral.py"

# Load devto-viral.py as a module
spec = importlib.util.spec_from_file_location("devto_viral", VIRAL_PATH)
dv = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dv)

# Load tracker; bail if already posted
posted = dv.load_json(dv.POSTED_FILE)
if not isinstance(posted, dict):
    posted = {}
if slug in posted:
    print(f"  ⏭  Already in tracker, skipping: {slug}")
    sys.exit(0)

# Load post file
post_path = SITE_DIR / "_posts" / f"{slug}.md"
if not post_path.exists():
    print(f"  ❌ Post file not found: {post_path}")
    sys.exit(1)

content = post_path.read_text(encoding="utf-8")

# Parse frontmatter (same logic as dv.get_unposted_blog_posts)
import re
fm = {}
if content.startswith("---"):
    end = content.index("---", 3)
    fm_block = content[3:end]
    for line in fm_block.splitlines():
        if ": " in line:
            key, val = line.split(": ", 1)
            fm[key.strip()] = val.strip().strip('"')

# Build the post dict the same way dv.get_unposted_blog_posts does
post = {
    "path": post_path,
    "title": fm.get("title", slug),
    "tags": fm.get("tags", "ai").replace("[", "").replace("]", "").split(","),
    "description": fm.get("description", ""),
}

print(f"  📝 Posting: {post['title']}")
print(f"     Tags: {[t.strip() for t in post['tags']]}")

# Build the dev.to article payload (this is the slow LLM step ~5-15s)
payload = dv.build_devto_article(post, content)

# Post it
result = dv.devto_post_article(payload)
if result and result.get("url"):
    posted[slug] = {
        "url": result["url"],
        "id": result.get("id"),
        "local_path": str(post_path),
        "posted_at": dv.DATE_STR,
        "canonical": payload.get("article", {}).get("canonical_url", ""),
    }
    dv.save_json(dv.POSTED_FILE, posted)
    print(f"  ✅ Posted: {result['url']}")
    sys.exit(0)
else:
    print(f"  ❌ Post failed: {post['title']}")
    sys.exit(1)
