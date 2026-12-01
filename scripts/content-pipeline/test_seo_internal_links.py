#!/usr/bin/env python3
"""
Regression tests for the SEO audit's internal-link check.

WHY THIS EXISTS
---------------
On 2026-12-01 the daily audit reported two broken internal links:

    ❌ internal link 404s: /quillfix/ (in about.html, index.html)
    ❌ internal link 404s: /slothsuite/ (in about.html, index.html)

Both were false alarms. `/quillfix/` is built by `TheSolai/quillfix` and
`/slothsuite/` by `TheSolai/slothsuite` — separate repositories, each with
its own GitHub Pages deployment, all published under the same apex domain.
Both URLs returned HTTP 200 and served the correct product page.

The audit resolved every root-relative link against the files in the site
repository and called anything it could not find "broken". That is wrong for
a path owned by a sibling repository: the file is not in this repo because
it was never going to be.

The old code got away with it only because `known_dirs` held a hand-kept
copy of the sibling deployments. `/terminaldeck/` was added by hand; the
next two products were not, so the list had already fallen behind before
this test existed. A manual list of sibling deployments fails the moment
the next product ships.

The fix asks the live site about any path the repository cannot resolve —
which is what the site's own `scripts/check-links.py` has always done. The
tests below pin all three behaviours:

  * a path served by another repository is NOT reported as broken;
  * a path that is genuinely gone IS still reported;
  * a network failure reports nothing, because "I could not check" is not
    "this is broken" — a check that guesses trains you to ignore it.

Run it directly — no test framework needed:

    python3 scripts/content-pipeline/test_seo_internal_links.py

It is also pytest-compatible: every check is a `test_` function.
"""

from __future__ import annotations

import importlib.util
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

_spec = importlib.util.spec_from_file_location(
    "seo_health", Path(__file__).resolve().parent / "seo-health.py"
)
seo = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(seo)


class FakeSite:
    """A throwaway site root the audit can point at."""

    def __init__(self, root: Path):
        self.root = root
        (root / "skills").mkdir(parents=True, exist_ok=True)
        (root / "blog").mkdir(parents=True, exist_ok=True)

    def write_page(self, name: str, body: str) -> Path:
        path = self.root / name
        path.write_text(
            "<!DOCTYPE html><html><head><title>A page</title></head>"
            f"<body>{body}</body></html>",
            encoding="utf-8",
        )
        return path


class LiveStatus:
    """Control what the live site answers for a given path.

    `codes` maps a path to the HTTP status the audit should see. Any path
    not listed answers 404, so an unlisted path behaves like a genuinely
    missing one.
    """

    def __init__(self, codes: dict):
        self.codes = codes
        self.requested: list[str] = []

    def __call__(self, url, timeout=15):
        path = url.replace(seo.BASE_URL, "")
        self.requested.append(path)
        return self.codes.get(path, 404)


def check_links_with(site: FakeSite, live_status):
    """Run the internal-link check against the fake site and fake live site."""
    saved_site = seo.SITE_DIR
    saved_head = seo.head_status
    seo.SITE_DIR = site.root
    seo.head_status = live_status
    try:
        return seo.check_internal_links()
    finally:
        seo.SITE_DIR = saved_site
        seo.head_status = saved_head


def test_sibling_deployment_is_not_reported_as_broken():
    """A path served by another repository is live, so it is not broken."""
    with tempfile.TemporaryDirectory() as tmp:
        site = FakeSite(Path(tmp))
        site.write_page(
            "index.html",
            '<a href="/quillfix/">See QuillFix</a>'
            '<a href="/slothsuite/">See Sloth Suite</a>',
        )
        live = LiveStatus({"/quillfix/": 200, "/slothsuite/": 200})
        issues = check_links_with(site, live)
        assert issues == [], f"sibling deployments wrongly reported: {issues}"
        assert "/quillfix/" in live.requested, "the live site was never asked"


def test_genuinely_missing_link_is_still_reported():
    """A path that 404s everywhere is a real defect and must be reported."""
    with tempfile.TemporaryDirectory() as tmp:
        site = FakeSite(Path(tmp))
        site.write_page("index.html", '<a href="/gone/">Gone</a>')
        live = LiveStatus({})  # every path answers 404
        issues = check_links_with(site, live)
        assert len(issues) == 1, f"expected exactly one issue, got {issues}"
        assert "/gone/" in issues[0], issues[0]


def test_network_failure_reports_nothing():
    """A network error is not evidence of a broken link."""
    with tempfile.TemporaryDirectory() as tmp:
        site = FakeSite(Path(tmp))
        site.write_page("index.html", '<a href="/quillfix/">See QuillFix</a>')
        live = LiveStatus({"/quillfix/": -1})  # network error
        issues = check_links_with(site, live)
        assert issues == [], f"a network error was reported as breakage: {issues}"


def test_local_file_links_are_never_probed():
    """A link that resolves in the repository needs no network call."""
    with tempfile.TemporaryDirectory() as tmp:
        site = FakeSite(Path(tmp))
        site.write_page("index.html", '<a href="/about.html">About</a>')
        (site.root / "about.html").write_text("<html></html>", encoding="utf-8")
        live = LiveStatus({})
        issues = check_links_with(site, live)
        assert issues == [], issues
        assert live.requested == [], f"unnecessary live probes: {live.requested}"


def test_probe_budget_is_enforced():
    """More unresolved paths than the budget are left unchecked, not failed.

    The paths that WERE probed still report normally — the budget limits how
    many live probes run, it does not excuse a link that genuinely 404s.
    Only the paths beyond the budget are left unchecked, and unchecked must
    not mean broken.
    """
    with tempfile.TemporaryDirectory() as tmp:
        site = FakeSite(Path(tmp))
        links = "".join(f'<a href="/p{i}/">P{i}</a>' for i in range(10))
        site.write_page("index.html", links)
        live = LiveStatus({})
        saved_budget = seo.MAX_LIVE_LINK_PROBES
        seo.MAX_LIVE_LINK_PROBES = 3
        try:
            issues = check_links_with(site, live)
        finally:
            seo.MAX_LIVE_LINK_PROBES = saved_budget
        assert len(live.requested) == 3, f"budget not enforced: {live.requested}"
        # The 3 probed paths answered 404, so they are real defects.
        assert len(issues) == 3, f"expected the 3 probed 404s, got {issues}"
        # The 7 beyond the budget were never probed, so they are not defects.
        for i in range(3, 10):
            assert not any(f"/p{i}/" in issue for issue in issues), (
                f"/p{i}/ was never probed but was reported as broken"
            )


if __name__ == "__main__":
    failures = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"  ✅ {name}")
            except AssertionError as error:
                failures += 1
                print(f"  ❌ {name}: {error}")
    print(f"\n{'FAILED' if failures else 'ALL PASS'}: {failures} failure(s)")
    sys.exit(1 if failures else 0)
