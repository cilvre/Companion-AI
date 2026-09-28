from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

AGENTS = (
    ROOT / ".opencode" / "agents" / "coder.md",
    ROOT / ".opencode" / "agents" / "repair-coder.md",
    ROOT / ".opencode" / "agents" / "reviewer.md",
)

DENIED_GIT_PATTERNS = (
    "*git checkout *",
    "*git restore *",
    "*git reset *",
    "*git clean *",
    "*git stash *",
    "*git switch *",
)


def test_bash_enabled_agents_hard_deny_destructive_git():
    for path in AGENTS:
        text = path.read_text(
            encoding="utf-8"
        )

        assert (
            '  bash:\n'
            '    "*": allow\n'
            in text
        ), path

        assert (
            "  bash: allow\n"
            not in text
        ), path

        for pattern in DENIED_GIT_PATTERNS:
            assert (
                f'    "{pattern}": deny\n'
                in text
            ), (
                path,
                pattern,
            )


def test_coder_and_repair_still_have_normal_shell_access():
    for name in (
        "coder.md",
        "repair-coder.md",
    ):
        text = (
            ROOT
            / ".opencode"
            / "agents"
            / name
        ).read_text(
            encoding="utf-8"
        )

        assert (
            '    "*": allow\n'
            in text
        )

        assert "grep: allow" in text
        assert "edit: allow" in text
