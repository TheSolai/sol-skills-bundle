#!/usr/bin/env python3
"""Delay-then-post wrapper. Uses time.sleep (immune to the kernel-scheduler
bug that hits bash's `sleep` on this Mac).

Usage: devto-delayed-post.py <delay_seconds> <slug>
"""
import sys
import time
import subprocess
from pathlib import Path

BUNDLE = Path("/Users/amre/Projects/sol-skills-bundle")
POSTER = BUNDLE / "scripts/content-pipeline/devto-poster-one.py"

if len(sys.argv) < 3:
    print("Usage: devto-delayed-post.py <delay_seconds> <slug>", file=sys.stderr)
    sys.exit(2)

delay = int(sys.argv[1])
slug = sys.argv[2]
print(f"[delayed-post] waiting {delay}s before posting {slug}", flush=True)
time.sleep(delay)
print(f"[delayed-post] firing post for {slug}", flush=True)
result = subprocess.run(
    ["python3", "-u", str(POSTER), slug],
    cwd=str(BUNDLE),
)
sys.exit(result.returncode)
