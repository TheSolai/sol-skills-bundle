#!/usr/bin/env python3
"""One-shot dev.to cross-poster. Posts ONE slug, exits.
No time.sleep(62) inside — each invocation is short-lived (~5-45s)
so the long-running-Python kernel-scheduler bug cannot strike.

Usage:
    python3 devto-poster-one.py <slug>

Exits 0 on OK/EXISTS, 1 on failure, 2 on bad usage.
"""

import sys
import importlib.util
import datetime
from pathlib import Path
from devto_key import load_devto_key

BUNDLE_DIR = Path("/Users/amre/Projects/sol-skills-bundle")
SITE_DIR = Path("/Users/amre/Projects/thesolai.github.io")
POSTER_PATH = BUNDLE_DIR / "scripts/content-pipeline/devto-poster.py"
DEVTO_API_KEY = load_devto_key()

# Load devto-poster.py as a module (filename has a hyphen so importlib is required)
spec = importlib.util.spec_from_file_location("devto_poster", POSTER_PATH)
dp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dp)


def main():
    if len(sys.argv) < 2:
        print("Usage: devto-poster-one.py <slug>", file=sys.stderr)
        sys.exit(2)
    slug = sys.argv[1]
    post_path = SITE_DIR / "_posts" / f"{slug}.md"
    if not post_path.exists():
        print(f"NOT_FOUND: {slug}", file=sys.stderr)
        sys.exit(1)
    tracker = dp.load_tracker()
    if slug in tracker:
        print(f"ALREADY_POSTED: {slug} -> {tracker[slug].get('url', '')}")
        sys.exit(0)

    meta, body = dp.load_post(post_path)
    title = meta.get("title", "")
    description = meta.get("description", "")
    tags_raw = meta.get("tags", [])
    tags = dp.devto_tags(tags_raw)
    canonical = dp.jekyll_url(post_path)
    devto_body = dp.body_to_devto(body, canonical_base="https://thesolai.github.io")
    devto_body += dp.devto_footer(canonical)

    if not title or len(devto_body) < 200:
        print(f"SKIP: too short or no title: {slug}")
        sys.exit(0)

    print(f"[{datetime.datetime.now():%Y-%m-%d %H:%M:%S}] Posting: {title}")
    print(f"  Tags: {tags}")
    print(f"  URL:  {canonical}")

    result = dp.post_to_devto(
        title=title,
        body=devto_body,
        tags=tags,
        description=description,
        api_key=DEVTO_API_KEY,
        canonical_url=canonical,
    )

    if result and result.get("__status") == "ok" and result.get("url"):
        tracker[slug] = {
            "url": result["url"],
            "id": result.get("id"),
            "posted_at": datetime.datetime.now().isoformat(),
            "canonical": canonical,
        }
        dp.save_tracker(tracker)
        print(f"OK: {result['url']}")
        sys.exit(0)
    elif result and result.get("__status") == "exists":
        tracker[slug] = {
            "url": result.get("url", ""),
            "id": result.get("id"),
            "posted_at": datetime.datetime.now().isoformat(),
            "canonical": canonical,
        }
        dp.save_tracker(tracker)
        print(f"EXISTS: {result.get('url', '')}")
        sys.exit(0)
    else:
        print(f"FAIL: {result}")
        sys.exit(1)


if __name__ == "__main__":
    main()
