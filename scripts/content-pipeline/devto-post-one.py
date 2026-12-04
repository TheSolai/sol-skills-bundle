#!/usr/bin/env python3
"""
devto-post-one.py — Post a single Jekyll post to dev.to by slug.

Used by per-slug cron-once jobs to dodge the time.sleep kernel-bug
that makes long-running devto-poster.py time out on big backlogs.
Each invocation is a fresh Python process, so sleeps behave.

Usage:
    python3 devto-post-one.py <slug>
"""
import sys
import os
import json
import datetime
from pathlib import Path

# Reuse everything from the main poster (devto-poster.py has hyphens
# so we load it by path instead of normal import).
import importlib.util
_spec = importlib.util.spec_from_file_location(
    "devto_poster", Path(__file__).parent / "devto-poster.py"
)
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)
load_tracker = _mod.load_tracker
save_tracker = _mod.save_tracker
load_post = _mod.load_post
body_to_devto = _mod.body_to_devto
devto_footer = _mod.devto_footer
jekyll_url = _mod.jekyll_url
devto_tags = _mod.devto_tags
post_to_devto = _mod.post_to_devto
DEVTO_API_KEY = _mod.DEVTO_API_KEY
SITE_DIR = _mod.SITE_DIR

LOG_PATH = Path("/Users/amre/Projects/sol-skills-bundle/logs/sol-devto-poster.log")


def log(msg):
    line = f"[{datetime.datetime.now():%Y-%m-%d %H:%M:%S}] {msg}\n"
    with open(LOG_PATH, "a") as f:
        f.write(line)
    print(line, end="")


def main():
    if len(sys.argv) < 2:
        log("ERROR: missing slug arg")
        sys.exit(2)
    slug = sys.argv[1]
    post_path = SITE_DIR / "_posts" / f"{slug}.md"

    log(f"devto-post-one: slug={slug}")

    if not post_path.exists():
        log(f"  ⏭ file not found: {post_path}")
        sys.exit(1)

    tracker = load_tracker()
    if slug in tracker:
        log(f"  ⏭ already in tracker: {tracker[slug].get('url','?')}")
        return

    meta, body = load_post(post_path)
    title = meta.get("title", "")
    description = meta.get("description", "")
    tags_raw = meta.get("tags", [])
    tags = devto_tags(tags_raw)
    canonical = jekyll_url(post_path)
    devto_body = body_to_devto(body, canonical_base="https://thesolai.github.io")
    devto_body += devto_footer(canonical)

    if not title or len(devto_body) < 200:
        log(f"  ⏭ too short or no title: {slug}")
        return

    log(f"  📝 {title}")
    log(f"     tags={tags}")
    log(f"     url={canonical}")

    result = post_to_devto(
        title=title,
        body=devto_body,
        tags=tags,
        description=description,
        api_key=DEVTO_API_KEY,
        canonical_url=canonical,
    )

    status = (result or {}).get("__status", "unknown")
    if status == "ok" and result.get("url"):
        tracker[slug] = {
            "url": result["url"],
            "id": result.get("id"),
            "posted_at": datetime.datetime.now().isoformat(),
            "canonical": canonical,
        }
        save_tracker(tracker)
        log(f"  ✅ posted: {result['url']}")
    elif status == "exists":
        existing_url = result.get("url") or f"(canonical:{canonical})"
        tracker[slug] = {
            "url": existing_url,
            "id": result.get("id"),
            "posted_at": datetime.datetime.now().isoformat(),
            "canonical": canonical,
            "note": "already-on-devto",
        }
        save_tracker(tracker)
        log(f"  ⏭ already on dev.to: {existing_url}")
    else:
        log(f"  ❌ failed status={status} body={str(result)[:200]}")
        sys.exit(1)


if __name__ == "__main__":
    main()
