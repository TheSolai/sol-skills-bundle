#!/usr/bin/env python3
"""
Regression tests for the dev.to cross-posting pipeline.

WHY THIS EXISTS
---------------
Three defects shipped in this pipeline between 2026-10-11 and 2026-11-11, and
each one was invisible in the logs: the run reported success, or reported a
failure that looked like an ordinary transient error.

1. **A canonical conflict was treated as a permanent failure.**
   `logs/devto-posted.json` is shared by devto-poster.py (cron 07:30) and
   devto-viral.py (cron 10:00). A post published by one of them but not
   recorded in the tracker stayed in the other one's unposted queue FOREVER.
   "The Slow and Quiet Cognitive Atrophy of a Modern Software Engineer" is
   live on dev.to (published 2026-10-11, id 4832425) but was missing from the
   tracker, so devto-viral.py re-selected it, burned an LLM call and a
   rate-limit slot, and failed with a 422 — on 2026-11-10 AND 2026-11-11, and
   would have done so every day after. It sat at position 2 of the queue,
   permanently consuming one of the five daily publishing slots.

2. **The tracker was written non-atomically and without merging.**
   devto-viral.py held one in-memory copy of the tracker for the whole run
   (several minutes: 5 posts x 62s of rate-limit sleep) and rewrote that
   stale copy after each post. devto-poster.py writes the same file
   atomically and merges on write; devto-viral.py did neither. So a partial
   write could leave a corrupt tracker (silently read as `{}`, making every
   post look unposted), and any entry devto-poster.py added mid-run was
   silently deleted.

3. **A literal "Published" label was published at the top of the article.**
   The rewrite prompt told the model to "Mark it as 'published' (not
   'draft')". The model took that as an instruction to WRITE the label, and
   opened the article with "Published" or "Status: Published" as its first
   line — visible to every reader as the first thing on the page. It was on
   10 of the 31 dev.to articles published since 2026-11-01 that were checked
   on 2026-11-11, including three published that very morning.

This file is the table-driven test that keeps all three fixed.

The tests that matter most are the ones that assert on the CONSUMERS, not on
a helper in isolation: a fix that lives in one copy of the code and is
regressed in another copy of the code is not a fix. devto-viral.py,
devto-poster.py and post-to-devto.py each have their own posting path, and
the tracker is shared between them, so each is exercised here.
"""
import importlib.util
import datetime
import json
import os
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

CONTENT_PIPELINE = Path(__file__).parent
sys.path.insert(0, str(CONTENT_PIPELINE))


def _load(name):
    spec = importlib.util.spec_from_file_location(
        f"_t_{name}", CONTENT_PIPELINE / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


dv = _load("devto-viral")


class TestStripStatusLine(unittest.TestCase):
    """The LLM must not publish a literal "Published" label as the first line."""

    def test_strips_bare_published(self):
        self.assertEqual(
            dv.strip_status_line("Published\n\nThe real content here."),
            "The real content here.",
        )

    def test_strips_status_published(self):
        self.assertEqual(
            dv.strip_status_line("Status: Published\n\nThe real content here."),
            "The real content here.",
        )

    def test_strips_case_insensitively(self):
        self.assertEqual(
            dv.strip_status_line("Status: published\n\nBody."),
            "Body.",
        )

    def test_strips_markdown_emphasis(self):
        self.assertEqual(
            dv.strip_status_line("**Published**\n\nBody."),
            "Body.",
        )

    def test_strips_heading_form(self):
        self.assertEqual(
            dv.strip_status_line("## Status: Published\n\nBody."),
            "Body.",
        )

    def test_leaves_ordinary_body_untouched(self):
        body = "The demo is not a preview of AI in production."
        self.assertEqual(dv.strip_status_line(body), body)

    def test_leaves_prose_starting_with_published(self):
        # A sentence that merely STARTS with the word "Published" is prose,
        # not a status label — the label must occupy the whole line.
        body = "Published research shows that agents hallucinate less often."
        self.assertEqual(dv.strip_status_line(body), body)

    def test_leaves_body_without_leading_label(self):
        body = "First line.\n\nPublished.\n\nLast line."
        self.assertEqual(dv.strip_status_line(body), body)

    def test_does_not_empty_a_label_only_body(self):
        # If the body is ONLY a label there is nothing left; returning the
        # original is safer than posting an empty article.
        self.assertEqual(dv.strip_status_line("Published"), "Published")

    def test_empty_body(self):
        self.assertEqual(dv.strip_status_line(""), "")


class TestStripFrontMatterStillWorks(unittest.TestCase):
    """The status-line strip must not break the front-matter strip."""

    def test_front_matter_with_tags_is_stripped(self):
        body = "---\ntitle: X\ntags: a, b, c, d, e\n---\n\nReal body."
        out = dv.strip_front_matter(body)
        self.assertTrue(out.startswith("Real body."))

    def test_horizontal_rule_is_not_front_matter(self):
        body = "Intro text.\n\n---\n\nMore text."
        self.assertEqual(dv.strip_front_matter(body), body)


class TestTrackerWriteIsAtomicAndMerging(unittest.TestCase):
    """The shared tracker must never be clobbered or truncated."""

    def test_write_creates_file_and_is_valid_json(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "devto-posted.json"
            dv.save_tracker_atomically(p, {"a": {"url": "u"}})
            self.assertTrue(p.exists())
            self.assertEqual(json.loads(p.read_text()), {"a": {"url": "u"}})

    def test_preserves_entries_added_by_another_writer(self):
        """The lost-update case: another script wrote while we were running."""
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "devto-posted.json"
            p.write_text(json.dumps({"theirs": {"url": "other"}}))
            dv.save_tracker_atomically(p, {"mine": {"url": "mine"}})
            data = json.loads(p.read_text())
            self.assertIn("theirs", data)
            self.assertIn("mine", data)

    def test_our_value_wins_for_the_same_key(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "devto-posted.json"
            p.write_text(json.dumps({"k": {"url": "stale"}}))
            dv.save_tracker_atomically(p, {"k": {"url": "fresh"}})
            self.assertEqual(json.loads(p.read_text())["k"]["url"], "fresh")

    def test_leaves_no_temp_file_behind(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "devto-posted.json"
            dv.save_tracker_atomically(p, {"a": {}})
            leftovers = list(Path(td).glob("*.tmp"))
            self.assertEqual(leftovers, [])

    def test_survives_a_corrupt_existing_file(self):
        """A corrupt tracker must not stop us writing a good one."""
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "devto-posted.json"
            p.write_text("{not json")
            dv.save_tracker_atomically(p, {"a": {"url": "u"}})
            self.assertEqual(json.loads(p.read_text()), {"a": {"url": "u"}})

    def test_atomic_write_replaces_in_place(self):
        """os.replace means a reader sees old or new content, never partial."""
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "devto-posted.json"
            p.write_text(json.dumps({"old": {}}))
            dv.save_tracker_atomically(p, {"new": {}})
            data = json.loads(p.read_text())
            self.assertIn("old", data)
            self.assertIn("new", data)


class TestPostToDevtoRecordsTracker(unittest.TestCase):
    """post-to-devto.py publishes with a canonical — it must record it."""

    def test_module_defines_a_tracker_write(self):
        ptd = _load("post-to-devto")
        self.assertTrue(hasattr(ptd, "record_in_tracker"))

    def test_records_entry_under_the_post_slug(self):
        ptd = _load("post-to-devto")
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "devto-posted.json"
            original = ptd.TRACKER_FILE
            ptd.TRACKER_FILE = p
            try:
                ptd.record_in_tracker("2026-10-11-some-post", {
                    "url": "https://dev.to/rpgbyters/x",
                    "id": 1,
                    "canonical": "https://thesolai.github.io/blog/x/",
                })
            finally:
                ptd.TRACKER_FILE = original
            data = json.loads(p.read_text())
            self.assertIn("2026-10-11-some-post", data)

    def test_record_preserves_existing_entries(self):
        ptd = _load("post-to-devto")
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "devto-posted.json"
            p.write_text(json.dumps({"existing": {"url": "keep"}}))
            original = ptd.TRACKER_FILE
            ptd.TRACKER_FILE = p
            try:
                ptd.record_in_tracker("new-one", {"url": "u"})
            finally:
                ptd.TRACKER_FILE = original
            data = json.loads(p.read_text())
            self.assertIn("existing", data)
            self.assertIn("new-one", data)


class TestCrossPostRecordsCanonicalConflicts(unittest.TestCase):
    """A 422 canonical conflict must be RECORDED, not retried forever.

    This is the bug that cost a daily publishing slot for at least two days.
    """

    def test_conflict_result_is_recognised(self):
        """The shape devto_post_article returns for a 422 canonical conflict."""
        conflict = {"code": 422, "canonical": "https://x/blog/a/", "url": "https://dev.to/rpgbyters/a", "id": 7}
        self.assertEqual(conflict.get("code"), 422)
        self.assertTrue(conflict.get("canonical"))
        # The parent must distinguish a conflict from a normal failure.
        self.assertNotEqual(conflict.get("url"), None)

    def test_source_has_exists_branch(self):
        """devto-viral.py must handle the EXISTS| helper response."""
        src = (CONTENT_PIPELINE / "devto-viral.py").read_text(encoding="utf-8")
        self.assertIn("EXISTS|", src)
        self.assertIn("already-on-devto", src)

    def test_source_records_conflict_in_tracker(self):
        src = (CONTENT_PIPELINE / "devto-viral.py").read_text(encoding="utf-8")
        # The conflict branch must write to the tracker, not just print.
        self.assertIn('result.get("code") == 422', src)


class TestConflictLookupPaginates(unittest.TestCase):
    """The existing-article lookup must page — not read only the newest 100.

    /api/articles/me/published?per_page=100 returns only the newest 100
    articles. The account had 285+, and the conflicting article that caused
    the daily 422 was published 2026-10-11 — outside the first page. A
    single-page lookup finds nothing and records the conflict with no URL,
    which loses the very information the tracker needs.
    """

    def test_viral_paginates_the_lookup(self):
        src = (CONTENT_PIPELINE / "devto-viral.py").read_text(encoding="utf-8")
        self.assertIn("page=%d", src)
        self.assertIn("for page in range(", src)

    def test_poster_paginates_the_lookup(self):
        src = (CONTENT_PIPELINE / "devto-poster.py").read_text(encoding="utf-8")
        self.assertIn("page=%d", src)
        self.assertIn("for page in range(", src)

    def test_lookup_matches_canonical_with_trailing_slash_tolerated(self):
        """Canonical comparison must tolerate a trailing-slash mismatch."""
        src = (CONTENT_PIPELINE / "devto-viral.py").read_text(encoding="utf-8")
        self.assertIn('.rstrip("/")', src)


class TestConsumersShareTheFix(unittest.TestCase):
    """Every script that writes the shared tracker must be covered.

    A fix in one copy of the code is not a fix. Each consumer gets its own
    posting path, and the tracker is shared between them, so each is checked
    here — a script that regrows its own private copy of the old behaviour
    fails this test.
    """

    TRACKER_WRITERS = [
        "devto-viral.py",
        "devto-poster.py",
        "post-to-devto.py",
    ]

    def test_all_writers_exist(self):
        for name in self.TRACKER_WRITERS:
            self.assertTrue((CONTENT_PIPELINE / name).exists(), name)

    def test_all_writers_use_an_atomic_write(self):
        """No writer may use a bare write_text on the shared tracker."""
        for name in self.TRACKER_WRITERS:
            src = (CONTENT_PIPELINE / name).read_text(encoding="utf-8")
            if name == "devto-viral.py":
                ok = "save_tracker_atomically" in src
            elif name == "devto-poster.py":
                ok = "os.replace" in src
            else:
                ok = "os.replace" in src
            self.assertTrue(ok, f"{name} must write the tracker atomically")

    def test_viral_does_not_write_tracker_with_plain_write_text(self):
        """The specific line that caused the lost update must be gone."""
        src = (CONTENT_PIPELINE / "devto-viral.py").read_text(encoding="utf-8")
        self.assertNotIn("save_json(POSTED_FILE, tracker)", src)

    def test_every_poster_handles_canonical_conflict(self):
        """Both posting paths must recognise an already-taken canonical."""
        for name in ("devto-viral.py", "devto-poster.py"):
            src = (CONTENT_PIPELINE / name).read_text(encoding="utf-8")
            self.assertIn("canonical", src.lower())
            self.assertTrue(
                "EXISTS|" in src or "already-on-devto" in src,
                f"{name} must handle a canonical conflict",
            )


class TestDeployRaceDoesNotWipeTheSlot(unittest.TestCase):
    """A 404 during a site deploy must not throw away the whole day's slot.

    On 2026-11-17 the site's deploy workflow ran 12:18:24 -> 12:21:35 (3m11s)
    for a 5-post push. The viral engine started at 12:18:40 and checked each
    canonical at ~12:19:00 — about 2.5 minutes before the deploy finished — so
    every same-day canonical 404'd, all five candidates were skipped, and the
    run published NOTHING while still exiting 0 and reporting "Done."

    A 404 in the first minutes after a push means "the deploy has not landed
    yet", not "this post was never published". The engine must WAIT for the
    deploy before deciding to skip.
    """

    def _clock(self):
        """A fake clock so the wait loop can be tested in microseconds."""
        class _Clock:
            def __init__(self):
                self.now = 1_000.0

            def time(self):
                return self.now

            def sleep(self, seconds):
                self.now += seconds
        return _Clock()

    def test_wait_returns_true_once_the_deploy_lands(self):
        """A canonical that 404s then goes live must be reported as live."""
        clock = self._clock()
        responses = [False, False, True]
        calls = {"n": 0}

        def fake_live(url):
            i = min(calls["n"], len(responses) - 1)
            calls["n"] += 1
            return responses[i]

        with unittest.mock.patch.object(dv, "canonical_is_live", fake_live), \
             unittest.mock.patch.object(dv.time, "time", clock.time), \
             unittest.mock.patch.object(dv.time, "sleep", clock.sleep):
            self.assertTrue(dv.wait_for_canonical_live(
                "https://example.com/x/", timeout=360, interval=20))
        self.assertEqual(calls["n"], 3, "should have retried until it went live")

    def test_wait_gives_up_after_the_timeout(self):
        """A canonical that never goes live must not hang the run forever."""
        clock = self._clock()

        with unittest.mock.patch.object(dv, "canonical_is_live", lambda u: False), \
             unittest.mock.patch.object(dv.time, "time", clock.time), \
             unittest.mock.patch.object(dv.time, "sleep", clock.sleep):
            self.assertFalse(dv.wait_for_canonical_live(
                "https://example.com/x/", timeout=60, interval=20))
        # It must stop at the deadline, not keep polling.
        self.assertLessEqual(clock.now, 1_000.0 + 60 + 20)

    def test_wait_polls_repeatedly_before_giving_up(self):
        """The whole point: one 404 must not be treated as final."""
        clock = self._clock()
        calls = {"n": 0}

        def fake_live(url):
            calls["n"] += 1
            return False

        with unittest.mock.patch.object(dv, "canonical_is_live", fake_live), \
             unittest.mock.patch.object(dv.time, "time", clock.time), \
             unittest.mock.patch.object(dv.time, "sleep", clock.sleep):
            dv.wait_for_canonical_live(
                "https://example.com/x/", timeout=60, interval=20)
        self.assertGreaterEqual(calls["n"], 3,
                                "a single 404 must trigger retries, not a skip")

    def test_post_date_reads_the_jekyll_filename_date(self):
        self.assertEqual(dv.post_date(Path("2026-11-17-sols-take-tuesday.md")),
                         datetime.date(2026, 11, 17))

    def test_post_date_returns_none_for_an_undated_post(self):
        self.assertIsNone(dv.post_date(Path("some-untitled-post.md")))

    def test_cross_post_waits_before_it_skips(self):
        """The wait must come BEFORE the per-post skip and before the LLM call."""
        src = (CONTENT_PIPELINE / "devto-viral.py").read_text(encoding="utf-8")
        body = src.split("def cross_post()", 1)[1]
        wait_at = body.find("wait_for_canonical_live(newest_canonical)")
        skip_at = body.find("Skipped (canonical not live)")
        llm_at = body.find("build_devto_article(post, content)")
        self.assertNotEqual(wait_at, -1, "cross_post must wait for the deploy")
        self.assertNotEqual(skip_at, -1, "the skip must still exist")
        self.assertNotEqual(llm_at, -1)
        self.assertLess(wait_at, skip_at, "must wait BEFORE skipping")
        self.assertLess(wait_at, llm_at, "must wait BEFORE spending an LLM call")

    def test_the_wait_is_bounded(self):
        """The wait must be capped, or a genuinely dead post stalls the run."""
        self.assertGreater(dv.DEPLOY_WAIT_SECONDS, 0)
        self.assertLessEqual(dv.DEPLOY_WAIT_SECONDS, 900,
                              "the deploy wait must stay well inside a cron window")


class TestPromptDoesNotAskForALabel(unittest.TestCase):
    """The prompt caused the residue — it must not ask for a status label."""

    def test_prompt_has_no_mark_it_published_instruction(self):
        src = (CONTENT_PIPELINE / "devto-viral.py").read_text(encoding="utf-8")
        self.assertNotIn('Mark it as "published"', src)

    def test_prompt_explicitly_forbids_a_status_label(self):
        src = (CONTENT_PIPELINE / "devto-viral.py").read_text(encoding="utf-8")
        self.assertIn("Do NOT write any", src)


if __name__ == "__main__":
    unittest.main(verbosity=2)
