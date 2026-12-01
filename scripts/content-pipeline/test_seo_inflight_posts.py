#!/usr/bin/env python3
"""
Regression tests for the SEO audit's handling of posts in the publish pipeline.

WHY THIS EXISTS
---------------
On 2026-11-17 the daily audit reported 7 issues. All 7 were false alarms:

  * 6 posts were reported as missing their Open Graph image. They had been
    written seconds earlier by the daily content pipeline, which renders the
    PNG after the Markdown — the audit was reading the site mid-publish.
  * 1 post was reported as not live (HTTP 404). It was genuinely not live
    yet: it had been written at 01:02 and not pushed to origin/main until
    12:16, so the deploy check hit it before the pipeline had shipped it.

Both false alarms share one cause: the audit could not tell "this post is
broken" from "this post has not been published yet". The deploy check had a
15-minute grace window for recently-written files, but the OG check had none,
and a grace window based on mtime cannot help a post that is hours old but
still unpublished.

The fix is to ask git what is actually published:

  * a post whose file is NOT on origin/main is in flight — its OG image has
    not been rendered and its permalink is not live yet;
  * a post whose file IS on origin/main but has no OG PNG is a genuine
    defect — its social card really would 404.

A check that always fails tells you nothing. These tests pin the behaviour so
the audit stays green for a healthy site and goes red for a real defect.

Run it directly — no test framework needed:

    python3 scripts/content-pipeline/test_seo_inflight_posts.py

It is also pytest-compatible: every check is a `test_` function.
"""

from __future__ import annotations

import importlib.util
import os
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

_spec = importlib.util.spec_from_file_location(
    "seo_health", Path(__file__).resolve().parent / "seo-health.py"
)
seo = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(seo)


LAYOUT = """<!DOCTYPE html>
<html><head>
<meta property="og:image" content="{{ page.image }}">
<meta property="og:title" content="{{ page.title }}">
<meta property="og:description" content="{{ page.description }}">
<meta name="twitter:image" content="{{ page.image }}">
<link rel="canonical" href="{{ site.url }}{{ page.url }}">
</head><body>{{ content }}</body></html>
"""


class FakeSite:
    """A throwaway site root that the audit can point at.

    The audit resolves the OG directory, the post layout and the posts
    themselves from SITE_DIR, so a real directory tree is needed for the
    checks to behave as they do in production.
    """

    def __init__(self, root: Path):
        self.root = root
        self.posts = root / "_posts"
        self.posts.mkdir(parents=True, exist_ok=True)
        (root / "og").mkdir(parents=True, exist_ok=True)
        (root / "_layouts").mkdir(parents=True, exist_ok=True)
        (root / "_layouts" / "post.html").write_text(LAYOUT, encoding="utf-8")

    def write_post(self, filename: str, title: str = "A Post",
                   description: str = "A description long enough to pass.",
                   body: str = "# A Post\n\nSome body text.") -> Path:
        fm = [
            "---",
            "layout: post",
            f'title: "{title}"',
            f'description: "{description}"',
            f"date: {filename[:10]}",
            "hero_image: /images/sol-avatar.png",
            "tags: [ai, analysis]",
            "author: Sol AI",
            "---",
        ]
        path = self.posts / filename
        path.write_text("\n".join(fm) + "\n\n" + body + "\n", encoding="utf-8")
        return path

    def write_og(self, post: Path) -> Path:
        png = self.root / "og" / f"{post.stem}.png"
        png.write_bytes(b"\x89PNG\r\n\x1a\n")
        return png

    def rel(self, post: Path) -> str:
        """The repo-relative path git would list for this post."""
        return post.relative_to(self.root).as_posix()


def age(path: Path, seconds: float) -> None:
    """Backdate a file's mtime so it is outside the grace window."""
    when = time.time() - seconds
    os.utime(path, (when, when))


class Published:
    """Control which files the audit believes are committed on origin/main."""

    def __init__(self, site: FakeSite, paths):
        self.paths = set(paths)

    def __enter__(self):
        self._saved = seo._PUBLISHED_PATHS
        seo._PUBLISHED_PATHS = self.paths
        return self

    def __exit__(self, *exc):
        seo._PUBLISHED_PATHS = self._saved
        return False


def run_in(site: FakeSite, fn):
    """Run a check with SITE_DIR pointed at the fake site."""
    saved = seo.SITE_DIR
    seo.SITE_DIR = site.root
    try:
        return fn()
    finally:
        seo.SITE_DIR = saved


def with_site(fn):
    """Decorator: give a test a FakeSite and patch SITE_DIR for its body."""
    def wrapper():
        with tempfile.TemporaryDirectory() as tmp:
            site = FakeSite(Path(tmp))
            run_in(site, lambda: fn(site))
    wrapper.__name__ = fn.__name__
    return wrapper


# ────────────────────────── the in-flight rule ──────────────────────────

@with_site
def test_a_fresh_post_missing_its_og_image_is_not_an_error(site):
    """A post written seconds ago has not had its PNG rendered yet.

    This is the exact shape of all 6 OG false alarms on 2026-11-17. It must
    be skipped, not reported — a report that fires on every healthy publish
    is a report nobody reads.
    """
    post = site.write_post("2026-11-17-quick-hits-tuesday.md")
    # No PNG written: the generator has not run yet.
    with Published(site, set()):
        issues = site and seo.check_og_images([post])
    assert not issues, f"expected no issues for an in-flight post, got: {issues}"


@with_site
def test_an_unpublished_post_missing_its_og_image_is_not_an_error(site):
    """A post that is not on origin/main has not been published yet.

    This is the case an mtime grace window cannot catch: the post can be
    hours old and still be waiting for the pipeline to ship it.
    """
    post = site.write_post("2026-11-17-quick-take-tuesday.md")
    age(post, 3600)  # an hour old — well outside any mtime grace window
    with Published(site, set()):  # never pushed
        issues = seo.check_og_images([post])
    assert not issues, f"expected no issues for an unpublished post, got: {issues}"


@with_site
def test_a_published_post_missing_its_og_image_is_still_an_error(site):
    """The grace must not hide a real defect.

    A post that IS on origin/main but has no PNG would ship a 404 social
    card. That is a genuine failure and the audit must still report it —
    otherwise the fix for the false alarms would have silenced the check.
    """
    post = site.write_post("2026-11-17-broken-card.md")
    age(post, 3600)
    with Published(site, {site.rel(post)}):
        issues = seo.check_og_images([post])
    assert issues, "expected an error for a published post with no OG image"
    assert any("missing og/" in i for i in issues), issues


@with_site
def test_a_published_post_with_its_og_image_is_clean(site):
    """The ordinary healthy case must stay quiet."""
    post = site.write_post("2026-11-17-fine.md")
    age(post, 3600)
    site.write_og(post)
    with Published(site, {site.rel(post)}):
        issues = seo.check_og_images([post])
    assert not issues, f"expected no issues for a healthy post, got: {issues}"


# ────────────────────────── the deploy rule ──────────────────────────

@with_site
def test_an_unpublished_post_is_not_reported_as_a_broken_deploy(site):
    """A post that was never pushed cannot be live, and is not a deploy fault.

    On 2026-11-17 this fired as "is not live (HTTP 404) — the site may not
    be deploying", sending the reader to GitHub Actions when the real cause
    was a post that the pipeline had not shipped yet.
    """
    post = site.write_post("2026-11-17-unpublished.md")
    age(post, 3600)

    checked = []

    def fake_fetch(url, timeout=20):
        checked.append(url)
        return 404, ""

    saved_fetch = seo.fetch
    seo.fetch = fake_fetch
    try:
        with Published(site, set()):  # never pushed
            issues = seo.check_deploy_freshness([post])
    finally:
        seo.fetch = saved_fetch

    assert not issues, f"expected no issues for an unpublished post, got: {issues}"
    assert not checked, f"an unpublished post should not be fetched, got {checked}"


@with_site
def test_a_published_post_that_is_not_live_is_still_an_error(site):
    """A post that IS on origin/main and still 404s proves the deploy broke.

    This is the failure the check exists to catch, and the fix must not
    silence it.
    """
    post = site.write_post("2026-11-17-broken-deploy.md")
    age(post, 3600)

    def fake_fetch(url, timeout=20):
        return 404, ""

    saved_fetch = seo.fetch
    seo.fetch = fake_fetch
    try:
        with Published(site, {site.rel(post)}):
            issues = seo.check_deploy_freshness([post])
    finally:
        seo.fetch = saved_fetch

    assert issues, "expected an error for a published post that is not live"
    assert any("is not live" in i for i in issues), issues


@with_site
def test_a_published_post_that_is_live_is_clean(site):
    """The healthy case stays quiet."""
    post = site.write_post("2026-11-17-live.md")
    age(post, 3600)

    def fake_fetch(url, timeout=20):
        return 200, "<html></html>"

    saved_fetch = seo.fetch
    seo.fetch = fake_fetch
    try:
        with Published(site, {site.rel(post)}):
            issues = seo.check_deploy_freshness([post])
    finally:
        seo.fetch = saved_fetch

    assert not issues, f"expected no issues for a live post, got: {issues}"


@with_site
def test_a_recent_post_is_skipped_even_when_it_is_published(site):
    """The original mtime grace window still applies.

    A post published seconds ago can be live before its CDN copy is warm.
    """
    post = site.write_post("2026-11-17-just-now.md")

    checked = []

    def fake_fetch(url, timeout=20):
        checked.append(url)
        return 404, ""

    saved_fetch = seo.fetch
    seo.fetch = fake_fetch
    try:
        with Published(site, {site.rel(post)}):
            issues = seo.check_deploy_freshness([post])
    finally:
        seo.fetch = saved_fetch

    assert not issues, f"expected no issues for a just-written post, got: {issues}"
    assert not checked, f"a just-written post should not be fetched, got {checked}"


# ────────────────────────── the published-path reader ──────────────────────────

def test_published_to_origin_is_conservative_when_git_is_unreadable():
    """If git's state cannot be read, treat the post as published.

    The audit must get STRICTER when its tooling breaks, not quieter: an
    unreadable repo means we cannot prove a post is in flight, so it is
    checked against the live URL like any other.
    """
    with tempfile.TemporaryDirectory() as tmp:
        post = FakeSite(Path(tmp)).write_post("2026-11-17-unknown.md")
        saved = seo._PUBLISHED_PATHS
        seo._PUBLISHED_PATHS = None
        try:
            assert seo.published_to_origin(post) is True
        finally:
            seo._PUBLISHED_PATHS = saved


def test_in_flight_uses_the_grace_window():
    """A post written just now is in flight; an old one is not."""
    with tempfile.TemporaryDirectory() as tmp:
        post = FakeSite(Path(tmp)).write_post("2026-11-17-timing.md")
        assert seo.in_flight(post) is True, "a just-written post must be in flight"
        age(post, seo.IN_FLIGHT_GRACE_SECONDS + 60)
        assert seo.in_flight(post) is False, "an old post must not be in flight"


if __name__ == "__main__":
    tests = [
        (name, fn)
        for name, fn in sorted(globals().items())
        if name.startswith("test_") and callable(fn)
    ]
    failures = []
    for name, fn in tests:
        try:
            fn()
            print(f"  ✅ {name}")
        except AssertionError as e:
            failures.append((name, e))
            print(f"  ❌ {name}: {e}")
        except Exception as e:  # noqa: BLE001
            failures.append((name, e))
            print(f"  ❌ {name}: {type(e).__name__}: {e}")

    print()
    if failures:
        print(f"❌ {len(failures)} of {len(tests)} checks failed")
        sys.exit(1)
    print(f"✅ All {len(tests)} checks passed")
