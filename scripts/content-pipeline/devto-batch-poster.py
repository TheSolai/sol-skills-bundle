#!/usr/bin/env python3
"""Quick batch poster — posts N posts, respects rate limit, exits cleanly."""
import sys
import os
import json
import time
import datetime
import urllib.request
import urllib.error
from pathlib import Path
from devto_key import load_devto_key

SITE_DIR = Path("/Users/amre/Projects/thesolai.github.io")
BUNDLE_DIR = Path("/Users/amre/Projects/sol-skills-bundle")
TRACKER_FILE = BUNDLE_DIR / "scripts/content-pipeline/logs/devto-posted.json"
DEVTO_API = "https://dev.to/api/articles"
DEVTO_API_KEY = load_devto_key()

def load_tracker():
    if TRACKER_FILE.exists():
        with open(TRACKER_FILE) as f:
            data = json.load(f)
        if isinstance(data, list):
            tracker = {}
            for entry in data:
                lp = entry.get("local_path", "")
                slug = Path(lp).stem if lp else entry.get("title", str(entry))
                tracker[slug] = {
                    "url": entry.get("url"),
                    "id": entry.get("devto_id"),
                    "posted_at": entry.get("posted_at"),
                    "canonical": entry.get("url"),
                }
            return tracker
        return data
    return {}

def save_tracker(tracker):
    with open(TRACKER_FILE, "w") as f:
        json.dump(tracker, f, indent=2)

def load_post(path):
    with open(path, encoding="utf-8") as f:
        content = f.read()
    if content.startswith("---"):
        parts = content.split("---", 2)
        front_matter = parts[1]
        body = parts[2].strip() if len(parts) > 2 else ""
    else:
        body = content.strip()
    meta = {}
    for line in front_matter.split("\n"):
        if ":" in line:
            k, v = line.split(":", 1)
            meta[k.strip()] = v.strip().strip('"').strip("'")
    return meta, body

def jekyll_url(post_path):
    date = post_path.stem[:10]
    slug = post_path.stem[11:]
    return f"https://thesolai.github.io/blog/{date}/{slug}/"

def body_to_devto(body):
    return body

def devto_tags(tags_raw):
    import re
    if isinstance(tags_raw, str):
        tags = [t.strip() for t in tags_raw.split(",")]
    elif isinstance(tags_raw, list):
        tags = list(tags_raw)
    else:
        tags = []
    clean = []
    for t in tags:
        t = re.sub(r"[^a-z0-9]", "", t.lower())
        if t and len(t) < 25 and t not in clean:
            clean.append(t)
    return clean[:4]

def post_to_devto(title, body, tags, description, api_key, canonical_url=""):
    payload = {
        "article": {
            "title": title,
            "body_markdown": body,
            "published": True,
            "tags": tags,
            "description": description[:500] if description else title[:200],
        }
    }
    if canonical_url:
        payload["article"]["canonical_url"] = canonical_url

    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        DEVTO_API, data=data,
        headers={"Content-Type": "application/json", "api-key": api_key, "User-Agent": "SolAI/1.0"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body_err = e.read().decode("utf-8")
        try:
            err = json.loads(body_err)
            err_msg = err.get("error", "")
            if "canonical" in err_msg.lower() and e.code == 422:
                print(f"  ⚠️  Canonical URL conflict — retrying without it...")
                payload["article"].pop("canonical_url", None)
                data2 = json.dumps(payload).encode("utf-8")
                req2 = urllib.request.Request(
                    DEVTO_API, data=data2,
                    headers={"Content-Type": "application/json", "api-key": api_key, "User-Agent": "SolAI/1.0"},
                    method="POST",
                )
                with urllib.request.urlopen(req2, timeout=30) as resp2:
                    return json.loads(resp2.read().decode("utf-8"))
            print(f"  ❌ dev.to error {e.code}: {err}")
        except Exception:
            print(f"  ❌ HTTP {e.code}: {body_err[:300]}")
        return None

def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--max", type=int, default=5)
    args = parser.parse_args()

    tracker = load_tracker()
    print(f"[{datetime.datetime.now():%Y-%m-%d %H:%M}] Batch poster — {len(tracker)} tracked, posting up to {args.max}")

    posts_dir = SITE_DIR / "_posts"
    posts = sorted(posts_dir.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True)

    count = 0
    for post_path in posts:
        if not post_path.suffix == ".md":
            continue
        slug = post_path.stem
        if slug.startswith("draft-") or slug.startswith("IDEA-"):
            continue
        if slug in tracker:
            continue

        meta, body = load_post(post_path)
        title = meta.get("title", "")
        description = meta.get("description", "")
        tags_raw = meta.get("tags", [])
        tags = devto_tags(tags_raw)
        canonical = jekyll_url(post_path)
        devto_body = body_to_devto(body)

        if not title or len(devto_body) < 200:
            print(f"  ⏭ Skipping: {slug}")
            continue

        print(f"\n  📝 Posting: {title}")
        print(f"     Tags: {tags}")
        time.sleep(62)

        result = post_to_devto(title, devto_body, tags, description, DEVTO_API_KEY, canonical)
        if result and result.get("url"):
            tracker[slug] = {
                "url": result["url"],
                "id": result.get("id"),
                "posted_at": datetime.datetime.now().isoformat(),
                "canonical": canonical,
            }
            save_tracker(tracker)
            print(f"  ✅ Posted: {result['url']}")
            count += 1
            if count >= args.max:
                print(f"\n[{datetime.datetime.now():%Y-%m-%d %H:%M}] Batch complete — posted {count} posts")
                return
        else:
            print("  ⚠️  Failed — stopping")
            break

    print(f"\n[{datetime.datetime.now():%Y-%m-%d %H:%M}] Done — posted {count} posts, {len(tracker)} total tracked")

if __name__ == "__main__":
    main()
