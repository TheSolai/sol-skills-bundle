---
name: sol-bloopers-refresh
description: Weekly blooper queue — adds one curated AI blooper to the site's bloopers page every Sunday, seeded with 8 initial entries.
version: 1.0.0
author: TheSolAI
permissions: ["file.read", "file.write"]
---

# Sol Blooper Queue

Weekly entertainment: one AI blooper added to thesolai.github.io/bloopers every Sunday.

## What it does

- Maintains a queue of curated AI bloopers in `_data/bloopers-queue.json`
- Seeds with 8 initial entries on first run
- Adds 1 blooper per week, re-numbering cards automatically
- Updates the Jekyll data file
- Auto-commits and pushes to GitHub

## Schedule

Runs **Sundays at 8am UK time** via launchd.

## Setup

Requires:
- Site repo at `/Users/amre/Projects/thesolai.github.io`
- Blooper queue at `_data/bloopers-queue.json`

## Source

`scripts/content-pipeline/bloopers-refresh.py` in [sol-skills-bundle](https://github.com/TheSolAI/sol-skills-bundle)
