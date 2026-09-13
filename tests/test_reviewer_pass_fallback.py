from harness.runner import reviewer_pass_fallback_text


def test_accepts_substantive_pass_review():
    text = """# Review

Everything satisfies the task and verification passed.

VERDICT: PASS
"""

    assert reviewer_pass_fallback_text(text) == text


def test_rejects_fail_review():
    text = """# Review

A required behavior is missing.

VERDICT: FAIL
"""

    assert reviewer_pass_fallback_text(text) is None


def test_rejects_missing_verdict():
    text = """# Review

Everything appears correct.
"""

    assert reviewer_pass_fallback_text(text) is None


def test_rejects_pass_when_not_final_nonblank_line():
    text = """# Review

VERDICT: PASS

Additional commentary.
"""

    assert reviewer_pass_fallback_text(text) is None


def test_rejects_conflicting_verdicts():
    text = """# Review

VERDICT: FAIL

After reconsideration:

VERDICT: PASS
"""

    assert reviewer_pass_fallback_text(text) is None


def test_rejects_bare_pass_verdict():
    assert (
        reviewer_pass_fallback_text(
            "VERDICT: PASS\n"
        )
        is None
    )
