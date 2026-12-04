#!/usr/bin/env python3
"""
Regression tests for the MiniMax output cleaner.

WHY THIS EXISTS
---------------
On 2026-11-07 the daily Sol's Take published a post whose body ended with
the model talking to itself about the draft ("Word count maybe 169. Good.
Need date maybe no..."), followed by a malformed closing think tag and a
duplicate of the article's opening sentence. The article underneath was
fine; the reasoning was stapled to the end of it, and nothing flagged the
output as broken.

These tests pin the three things that let that through:

  1. reasoning that arrives AFTER the article (no preamble to detect),
  2. a malformed think tag carrying an invisible character,
  3. the absence of any gate that refuses to publish tainted text.

It also pins the LOCAL FALLBACK TIER (added 2026-12-02): every model in
MINIMAX_MODEL_FALLBACKS is a MiniMax model, so a token outage took down the
whole chain at once and the caller dropped to its deterministic template —
which was then committed and pushed to GitHub as if it were a real post. The
tier is tested against STUB servers so the test needs neither the network nor
a running Ollama.

Run it directly — no test framework needed:

    python3 scripts/content-pipeline/test_minimax_helper.py

It is also pytest-compatible: every check is a `test_` function.
"""

from __future__ import annotations

import http.server
import json
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _minimax_helper as helper  # noqa: E402
from _minimax_helper import (  # noqa: E402
    looks_contaminated,
    strip_thinking,
)


# The body the model actually returned on 2026-11-07, contamination and all.
# The invisible character in the think tag is reproduced explicitly so the
# test does not depend on a copy-paste that lost it.
CONTAMINATED_2026_11_07 = (
    "Calling AI “not creative” because it has no consciousness confuses "
    "creativity with a séance. Creativity is making something new, useful, "
    "surprising, or emotionally resonant.\n"
    "\n"
    "The real question is not whether AI can create. It obviously can. The "
    "question is who exercises taste: chooses the brief, rejects the "
    "mediocre output, and accepts responsibility for the final work.\n"
    "\n"
    "AI can be creative. The dangerous delusion is that anyone using it "
    "deserves the credit.\n"
    "\n"
    'Word count maybe 169. Good. Need date maybe no. "specific experience" '
    "claim grounded in every week maybe lacking.\n"
    "\n"
    "Let's formulate.</\u200bmm:think>Calling AI “not creative” because it "
    "lacks consciousness confuses creativity with a séance.\n"
)

CLEAN_ARTICLE_PARTS = (
    "Calling AI “not creative” because it has no consciousness confuses "
    "creativity with a séance.",
    "The real question is not whether AI can create.",
    "AI can be creative. The dangerous delusion is that anyone using it "
    "deserves the credit.",
)


def test_contaminated_body_is_detected():
    assert looks_contaminated(CONTAMINATED_2026_11_07), (
        "the model's own notes must be detected as contamination"
    )


def test_contaminated_body_is_cleaned():
    cleaned = strip_thinking(CONTAMINATED_2026_11_07)
    assert not looks_contaminated(cleaned), "the cleaned body must be clean"
    for part in CLEAN_ARTICLE_PARTS:
        assert part in cleaned, f"the article lost: {part!r}"
    assert "Word count maybe" not in cleaned, "the scratchpad survived"
    assert "Let's formulate" not in cleaned, "the scratchpad survived"
    # The duplicate opening sentence is what followed the stray tag.
    assert cleaned.count("confuses creativity with a séance") == 1, (
        "the duplicate article that followed the stray tag survived"
    )


def test_stray_think_tag_is_cut():
    text = "The article itself is fine.\n\n</\u200bmm:think>The article again."
    cleaned = strip_thinking(text)
    assert cleaned == "The article itself is fine.", repr(cleaned)
    assert looks_contaminated(text), "a stray think tag is contamination"


def test_preamble_shape_is_still_stripped():
    """The original behaviour — reasoning first — must not regress."""
    text = (
        "Thinking Process:\n"
        "1. Consider the angle.\n"
        "Let's write it.\n"
        "\n"
        "The actual article starts here and runs to a clean end."
    )
    cleaned = strip_thinking(text)
    assert cleaned == "The actual article starts here and runs to a clean end.", repr(cleaned)


def test_legitimate_prose_is_untouched():
    """Real prose must never be eaten by the cleaner."""
    samples = [
        "Wait, the real problem is that nobody prices the mistake.",
        "Note: the thing about agents is they never ask for help.",
        "Good. Next question is who pays for the inference.",
        "The word count of the contract matters more than the pitch.",
        'He said, "Let\'s write a better ending." Then he deleted it.',
        "Hedge funds and hedgehogs: the distinction matters here.",
    ]
    for sample in samples:
        assert not looks_contaminated(sample), f"false positive on: {sample!r}"
        assert strip_thinking(sample) == sample, f"prose was altered: {sample!r}"


def test_model_notes_are_detected():
    notes = [
        "Word count maybe 169. Good. Need date maybe no.",
        "Let's formulate.",
        "Real pattern noticed: meetings.",
        "Hmm, let me rewrite this bit.",
        "Length: 400 words, no headings.",
    ]
    for note in notes:
        assert looks_contaminated(note), f"not detected: {note!r}"


# ── Local fallback tier ─────────────────────────────────────────────────────
#
# A MiniMax token outage must NOT end in a template stub published to GitHub.
# These use stub servers so the behaviour is pinned without the network and
# without a running Ollama.

LOCAL_PROSE = (
    "The pipeline did not stop. It changed hands. A local model took the brief "
    "and wrote the piece, which is a far better outcome than a link dump."
)
MINIMAX_PROSE = "This came from MiniMax and should be preferred when it works."


class _StubHandler(http.server.BaseHTTPRequestHandler):
    """Answers every POST with the status and body the test configured."""

    def do_POST(self):  # noqa: N802 - the name is fixed by BaseHTTPRequestHandler
        try:
            raw = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        except Exception:
            raw = b""
        # Keep the raw request around so a subclass can inspect it. It MUST be
        # read here and only here: reading it twice blocks the handler.
        self.server.last_body = raw
        body = json.dumps(self.server.stub_body).encode()
        self.send_response(self.server.stub_status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def _start_stub(status, body):
    server = http.server.HTTPServer(("127.0.0.1", 0), _StubHandler)
    server.stub_status = status
    server.stub_body = body
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, "http://127.0.0.1:%d" % server.server_address[1]


class _Stub:
    """Context manager that swaps the helper's endpoints for stub servers."""

    def __init__(self, minimax_status, minimax_body, local_body):
        self.minimax_status = minimax_status
        self.minimax_body = minimax_body
        self.local_body = local_body
        self._saved = {}

    def __enter__(self):
        self._minimax_server, minimax_url = _start_stub(
            self.minimax_status, self.minimax_body
        )
        self._local_server, local_url = _start_stub(200, self.local_body)
        self._saved = {
            "MINIMAX_URL": helper.MINIMAX_URL,
            "LOCAL_URL": helper.LOCAL_URL,
            "LOCAL_MODELS": helper.LOCAL_MODELS,
        }
        helper.MINIMAX_URL = minimax_url
        helper.LOCAL_URL = local_url
        helper.LOCAL_MODELS = ("stub-local",)
        return self

    def __exit__(self, *exc):
        helper.MINIMAX_URL = self._saved["MINIMAX_URL"]
        helper.LOCAL_URL = self._saved["LOCAL_URL"]
        helper.LOCAL_MODELS = self._saved["LOCAL_MODELS"]
        self._minimax_server.shutdown()
        self._local_server.shutdown()
        return False


def test_local_tier_writes_when_minimax_is_out_of_tokens():
    """A MiniMax token outage must produce prose, not None.

    None is what sent the caller to its deterministic template — and that
    template is what got committed and pushed to GitHub.
    """
    with _Stub(
        429,
        {"error": {"message": "insufficient tokens"}},
        {"message": {"content": LOCAL_PROSE}},
    ):
        text = helper.minimax_generate(
            "Write a short piece.", api_key="sk-test", max_tokens=800, retries=1
        )
    assert text == LOCAL_PROSE, f"the local tier did not answer: {text!r}"


def test_minimax_is_still_preferred_when_it_works():
    """The tier is a fallback, not a replacement."""
    with _Stub(
        200,
        {"content": [{"type": "text", "text": MINIMAX_PROSE}]},
        {"message": {"content": LOCAL_PROSE}},
    ):
        text = helper.minimax_generate(
            "Write a short piece.", api_key="sk-test", max_tokens=800, retries=1
        )
    assert text == MINIMAX_PROSE, f"MiniMax was not preferred: {text!r}"


def test_local_tier_can_be_switched_off():
    """SOL_LOCAL_FALLBACK=0 must restore the old behaviour exactly."""
    import os

    previous = os.environ.get("SOL_LOCAL_FALLBACK")
    os.environ["SOL_LOCAL_FALLBACK"] = "0"
    try:
        with _Stub(
            429,
            {"error": {"message": "insufficient tokens"}},
            {"message": {"content": LOCAL_PROSE}},
        ):
            text = helper.minimax_generate(
                "Write a short piece.", api_key="sk-test", max_tokens=800, retries=1
            )
    finally:
        if previous is None:
            os.environ.pop("SOL_LOCAL_FALLBACK", None)
        else:
            os.environ["SOL_LOCAL_FALLBACK"] = previous
    assert text is None, f"the tier should be off, got: {text!r}"


def test_local_tier_works_without_any_minimax_key():
    """No key is a different failure from no tokens; a local model still helps."""
    import os

    previous = os.environ.get("MINIMAX_API_KEY")
    os.environ.pop("MINIMAX_API_KEY", None)
    saved_path = helper.MINIMAX_KEY_PATH
    helper.MINIMAX_KEY_PATH = Path("/nonexistent/minimax-key.txt")
    try:
        with _Stub(
            200,
            {"content": [{"type": "text", "text": MINIMAX_PROSE}]},
            {"message": {"content": LOCAL_PROSE}},
        ):
            text = helper.minimax_generate(
                "Write a short piece.", api_key="", max_tokens=800, retries=1
            )
    finally:
        helper.MINIMAX_KEY_PATH = saved_path
        if previous is not None:
            os.environ["MINIMAX_API_KEY"] = previous
    assert text == LOCAL_PROSE, f"no-key path did not reach the local tier: {text!r}"


def test_local_tier_disables_thinking():
    """The request MUST carry think=false.

    These are reasoning models. With thinking left on they spend the whole
    token budget planning and return an EMPTY completion, which is
    indistinguishable from a failed call. Measured 2026-12-02: qwen3.5:35b
    with 4000 tokens of budget returned 0 words; with think=false the same
    prompt returned 148 words in 1.9s.
    """
    captured = {}

    class _CaptureHandler(_StubHandler):
        def do_POST(self):  # noqa: N802
            super().do_POST()
            try:
                captured["body"] = json.loads(self.server.last_body)
            except Exception:
                captured["body"] = None

    server = http.server.HTTPServer(("127.0.0.1", 0), _CaptureHandler)
    server.stub_status = 200
    server.stub_body = {"message": {"content": LOCAL_PROSE}}
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    saved = (helper.LOCAL_URL, helper.LOCAL_MODELS)
    helper.LOCAL_URL = "http://127.0.0.1:%d" % server.server_address[1]
    helper.LOCAL_MODELS = ("stub-local",)
    try:
        helper.local_generate("Write a short piece.", max_tokens=500)
    finally:
        helper.LOCAL_URL, helper.LOCAL_MODELS = saved
        server.shutdown()

    body = captured.get("body") or {}
    assert body.get("think") is False, f"think was not disabled: {body.get('think')!r}"
    assert body.get("stream") is False, "the local call must not stream"


def main() -> int:
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    failed = 0
    for test in tests:
        try:
            test()
        except AssertionError as e:
            failed += 1
            print(f"FAIL  {test.__name__}: {e}")
        else:
            print(f"ok    {test.__name__}")
    print(f"\n{len(tests) - failed}/{len(tests)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
