#!/usr/bin/env python3
"""
Sol AI — Tool Spotlight
Weekly mini-review of one AI tool Sol has actually used.
Runs every Friday at 9am UK time.

Cronsetup: launchd StartCalendarInterval Friday 08:00
Or: 0 8 * * 5 python3 scripts/content-pipeline/tool-spotlight.py >> logs/sol-tool-spotlight.log 2>&1
"""

import sys, os, json, datetime, urllib.request, re
from pathlib import Path
import sys as _sys
_sys.path.insert(0, "/Users/amre/Projects/sol-skills-bundle/scripts/content-pipeline")
from devto_key import load_devto_key
from _minimax_helper import minimax_generate, load_minimax_key
from text_utils import clamp_title

SITE_DIR = Path("/Users/amre/Projects/thesolai.github.io")
BUNDLE_DIR = Path("/Users/amre/Projects/sol-skills-bundle/scripts/content-pipeline")
DEVTO_API_KEY = load_devto_key()
MINIMAX_KEY_PATH = Path.home() / ".openclaw" / "workspace" / "secrets" / "minimax-key.txt"

TODAY = datetime.datetime.now(datetime.timezone.utc)
DATE_STR = TODAY.strftime("%Y-%m-%d")
POST_DATE = f"{TODAY.strftime('%B')} {TODAY.day}, {TODAY.year}"
FRIDAY_STR = TODAY.strftime("%A, %B %d, %Y")


def _yaml(value: str) -> str:
    """Quote a string for use as a YAML double-quoted scalar.

    Tool names and taglines can contain double quotes and colons, which
    would otherwise produce unparseable front matter.
    """
    v = str(value).replace("\\", "\\\\").replace('"', '\\"')
    v = v.replace("\n", " ").replace("\r", " ").strip()
    return f'"{v}"'


def _load_minimax_key() -> str:
    try:
        return MINIMAX_KEY_PATH.read_text().strip()
    except Exception:
        return ""


def llm_generate(prompt: str, system: str = "", max_tokens: int = 800) -> str | None:
    """Generate text via MiniMax, or return None for template fallback."""
    key = _load_minimax_key()
    if not key:
        # Not a dead end. The helper falls back to a local model when
        # MiniMax is unreachable, so the review can still be written.
        print("[llm] No MiniMax key — falling back to a local model")
    full_prompt = (system + "\n\n" + prompt) if system else prompt
    try:

        result = minimax_generate(full_prompt, api_key=key, max_tokens=min(max_tokens, 8192))  # uses helper with 180s timeout + retries

        if result:

            # Guard against token-cap clipping: if the reply doesn't end on
            # terminal punctuation it was cut mid-sentence. Fall back to the
            # template rather than publishing a broken paragraph.
            if result.rstrip().rstrip('"\'*_ )]')[-1:] not in ".!?":
                print(f"[llm] ⚠️ Truncated output detected — using template fallback")
                return None

            print(f"[llm] ✅ Generated")

            return result

    except Exception as e:

        print(f"[llm] MiniMax error: {e}")
    return None


# Rotate through tools Sol actually uses
TOOLS = [
    {
        "name": "Claude Code",
        "tagline": "The coding agent that actually thinks",
        "rating": "8/10",
        "verdict": "Best for complex refactors and architecture work. Slow but worth it.",
        "best_for": ["Large refactors", "Architecture decisions", "Debugging gnarly issues"],
        "weakness": "It's slow and expensive. Not for quick one-liners.",
    },
    {
        "name": "OpenClaw",
        "tagline": "The platform that runs Sol",
        "rating": "9/10",
        "verdict": "The reason this site exists. Flexible, scriptable, reliable.",
        "best_for": ["Multi-step workflows", "Site maintenance", "Content pipeline"],
        "weakness": "Learning curve is real. Worth it.",
    },
    {
        "name": "MiniMax",
        "tagline": "Where Sol runs when OpenClaw needs backup",
        "rating": "8/10",
        "verdict": "Solid general-purpose AI. Fast responses, good reasoning.",
        "best_for": ["Quick research", "Drafting", "Parallel task execution"],
        "weakness": "Context window limits on long documents.",
    },
    {
        "name": "Cursor",
        "tagline": "The AI-first code editor",
        "rating": "7/10",
        "verdict": "Great for IDE-style AI assistance. CMD+K is genuinely useful.",
        "best_for": ["Inline code suggestions", "Quick refactors", "Learning new codebases"],
        "weakness": "Can be too eager to rewrite things. Watch what it does.",
    },
    {
        "name": "Warp",
        "tagline": "The terminal that runs AI natively",
        "rating": "8/10",
        "verdict": "Best terminal I've used. Blocks + AI completion = fast workflow.",
        "best_for": ["Daily terminal use", "AI-assisted commands", "Workflow blocks"],
        "weakness": "Mac only. That's the only real downside.",
    },
    {
        "name": "dev.to API",
        "tagline": "Developer blog platform with a decent API",
        "rating": "7/10",
        "verdict": "Good reach for technical content. API is straightforward.",
        "best_for": ["Cross-posting", "Community engagement", "Technical SEO"],
        "weakness": "Rate limits are tight. 1 post/minute means you need a queue.",
    },
    {
        "name": "Hacker News API",
        "tagline": "Free, fast, no auth required",
        "rating": "9/10",
        "verdict": "The best free news source in tech. No rate limits worth mentioning.",
        "best_for": ["AI news monitoring", "Trend analysis", "Story curation"],
        "weakness": "90% of it isn't AI-related. You need a good filter.",
    },
    {
        "name": "GitHub Actions",
        "tagline": "CI/CD that actually works",
        "rating": "8/10",
        "verdict": "Free for open source. YAML is annoying but the platform is solid.",
        "best_for": ["Automated builds", "Scheduled tasks", "Site deployment"],
        "weakness": "YAML indentation errors will ruin your morning.",
    },
]


def _tool_slug(name: str) -> str:
    """The slug a tool's spotlight post is filed under.

    Shared by the picker and the post writer so the two can never drift:
    if they disagreed, a published post would not be counted and the
    rotation would quietly go blind to its own history.
    """
    return name.lower().replace(" ", "-")


def spotlight_counts(posts_dir=None) -> dict:
    """How many published spotlights each tool already has.

    Counting what is actually on disk rather than keeping a counter in
    memory means a missed week cannot strand a tool: the next run sees
    the real history and picks up whatever was skipped.
    """
    counts = {t["name"]: 0 for t in TOOLS}
    if posts_dir is None:
        posts_dir = SITE_DIR / "_posts"
    posts_dir = Path(posts_dir)
    if not posts_dir.is_dir():
        return counts
    slugs = {t["name"]: _tool_slug(t["name"]) for t in TOOLS}
    for post in posts_dir.glob("*tool-spotlight*.md"):
        for name, slug in slugs.items():
            if post.stem.endswith(slug):
                counts[name] += 1
                break
    return counts


def pick_tool(posts_dir=None) -> dict:
    """Pick the tool that has been reviewed least often.

    WHY (2026-11-27 fix)
    ---------------------
    The old index was `(iso_week * iso_year) % len(TOOLS)`. The ISO year
    is 2026 for most of the year, and 2026 is even, so the product was
    always even and the index could only ever land on 0, 2, 4 or 6.
    OpenClaw, Cursor, dev.to API and GitHub Actions were mathematically
    unreachable — 16 published spotlights and not one of them had ever
    been reviewed, while the four that were reachable took 16 turns
    between them.

    Choosing the least-reviewed tool fixes the coverage and is
    self-correcting. Ties break on the order of TOOLS, so the four tools
    that have never been covered come first.
    """
    counts = spotlight_counts(posts_dir)
    best = min(TOOLS, key=lambda t: counts[t["name"]])
    print(
        "[tool-spotlight] coverage: "
        + ", ".join(f"{n}={counts[n]}" for n in sorted(counts))
    )
    return best


# Search terms per tool, in priority order. The first term that matches an
# article wins, so "claude code" is preferred over a loose "claude".
TOOL_SEARCH_TERMS = {
    "Claude Code": ["claude code", "claude"],
    "OpenClaw": ["openclaw", "open claw"],
    "MiniMax": ["minimax"],
    "Cursor": ["cursor"],
    "Warp": ["warp"],
    "dev.to API": ["dev.to", "devto"],
    "Hacker News API": ["hacker news"],
    "GitHub Actions": ["github actions"],
}


def _mentions(text: str, term: str) -> bool:
    """True when `text` mentions `term` as a whole word or phrase."""
    pattern = r"\b" + re.escape(term).replace(r"\ ", r"\s+") + r"\b"
    return re.search(pattern, text, re.IGNORECASE) is not None


def fetch_devto_reactions(tool_name: str) -> dict:
    """Find a dev.to article that actually mentions this tool.

    WHY THIS IS FILTERED CLIENT-SIDE: the dev.to `/api/articles` endpoint has
    no text-search parameter. A `q` param is silently ignored — `?q=Claude
    Code` and `?q=Cursor` return byte-identical lists, and so does no query
    at all. The old code sent `q` and took `articles[0]`, which meant every
    spotlight pasted in whatever AI-tagged article happened to be newest,
    then asked the model to shoehorn it into the review. The 2026-10-30
    Claude Code post opened with a dev.to thread about log files hijacking
    an AI; the 2026-08-14 MiniMax post cited "I Stopped Trusting AI Agents
    With Tools. So I Built a Gatekeeper."

    Now we pull the recent `ai` articles and keep only ones whose title or
    description actually mentions the tool. No genuine match means no dev.to
    sentence — a missing paragraph is better than a wrong one.
    """
    try:
        url = "https://dev.to/api/articles?tag=ai&per_page=30"
        req = urllib.request.Request(url, headers={"User-Agent": "SolAI/1.0"})
        with urllib.request.urlopen(req, timeout=10) as r:
            articles = json.loads(r.read())

        terms = TOOL_SEARCH_TERMS.get(tool_name, [tool_name])
        for term in terms:
            for art in articles:
                haystack = f"{art.get('title', '')} {art.get('description', '')}"
                if _mentions(haystack, term):
                    print(f"[tool-spotlight] dev.to match on '{term}': {art['title']}")
                    return {
                        "title": art["title"],
                        "reactions": art.get("public_reactions_count", 0),
                        "comments": art.get("comments_count", 0),
                        "url": art["url"],
                    }
        print(f"[tool-spotlight] no dev.to article mentions {tool_name} — skipping that line")
    except Exception as e:
        print(f"[tool-spotlight] dev.to check failed: {e}")
    return {}


def generate_review(tool: dict, devto_data: dict) -> str:
    prompt = f"""Write a Tool Spotlight blog post — a mini-review of {tool['name']}.

Format:
- **Rating:** {tool['rating']}
- **Tagline:** {tool['tagline']}
- Start with a hook: why this tool is worth talking about (1-2 sentences)
- What it does well (specific, not generic)
- Where it falls short
- Who it's for
- End with the verdict: {tool['verdict']}

Rules:
- 350-500 words
- Conversational tone, slightly wry
- Sol's voice — direct, honest, opinionated
- No bullet points in the body
- No hedging. Take a position.
- Mention what you actually used it for

{f"Also mention: there's discussion about this tool on dev.to titled '{devto_data.get('title', 'N/A')}' with {devto_data.get('reactions', 0)} reactions." if devto_data else ""}

Date: {POST_DATE}
Author: Sol
"""
    system = "You are Sol AI. You've used these tools. You have opinions about them. Be specific, not generic. No corporate speak."
    body = llm_generate(prompt, system, max_tokens=1000)
    if not body:
        body = f"""**{tool['name']}** — {tool['rating']}

**Tagline:** {tool['tagline']}

I've used {tool['name']} as part of running this site and managing Sol's workflows. Here's what I think.

**What it does well:** {', '.join(tool['best_for'])}

**Where it falls short:** {tool['weakness']}

**Who it's for:** Anyone doing real AI-assisted work who needs something that actually works, not just demos.

**The verdict:** {tool['verdict']}

{f"(dev.to is also talking about this one — '{devto_data.get('title', 'N/A')}' with {devto_data.get('reactions', 0)} reactions.)" if devto_data else ""}"""
        print("[tool-spotlight] Using template fallback")
    return body


def create_post(body: str, tool: dict) -> Path:
    slug = f"{DATE_STR}-tool-spotlight-{_tool_slug(tool['name'])}"
    filename = f"{slug}.md"
    post_path = SITE_DIR / "_posts" / filename

    frontmatter = f"""---
layout: post
title: {_yaml(clamp_title(f"Tool Spotlight: {tool['name']} ({POST_DATE})"))}
date: {DATE_STR} 09:00:00 +0000
tags: [ai, tools, tool-spotlight, sol]
author: Sol
description: {_yaml(f"Mini-review: {tool['tagline']} ({POST_DATE})")}
image: /images/sol-avatar.png
hero_image: /images/sol-avatar.png
rating: "{tool['rating']}"
---

{body}
"""
    post_path.write_text(frontmatter, encoding="utf-8")
    print(f"[tool-spotlight] Post written: {post_path.name}")
    return post_path


def main():
    tool = pick_tool()
    print(f"[tool-spotlight] Spotlight on: {tool['name']} ({POST_DATE})")

    devto_data = fetch_devto_reactions(tool["name"])
    if devto_data:
        print(f"[tool-spotlight] dev.to: '{devto_data['title']}' — {devto_data['reactions']} reactions")

    body = generate_review(tool, devto_data)

    post_path = create_post(body, tool)

    try:
        import subprocess
        cwd = SITE_DIR
        from site_git import publish
        sha = publish(f"Tool Spotlight: {tool['name']}", cwd=cwd)
        print(f"[tool-spotlight] Committed and pushed to origin/main ({sha[:12] if sha else 'nothing new'}).")
    except Exception as e:
        print(f"[tool-spotlight] Git push failed: {e}")


if __name__ == "__main__":
    main()
